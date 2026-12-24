"""Validation, resilient extraction and workbook generation for AL-HALAL."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
from typing import Callable, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

INPUT_FIELDS = ("S.NO.", "Date", "Emirate", "Flat Number", "DESCRIPTION", "QTY", "TOTAL IN AED")
EXPORT_FIELDS = ("S.NO.", "Date", "Emirate", "Flat Number", "DESCRIPTION", "QTY",
                 "UNIT PRICE", "TOTAL IN AED", "5% VAT", "TOTAL IN COST")
EVIDENCE_FIELDS = ("Reported VAT", "Reported net total")
TEXT_FIELDS = INPUT_FIELDS[:5]
# Compatibility with the shop's original monthly spreadsheet.
VAT_RATE = Decimal("0.05")
MONEY = Decimal("0.01")
UNKNOWN = {"unknown", "n/a", "none", "null", "nan", "<na>", "nat", "-", ""}
MAX_AMOUNT = Decimal("99999999.99")


@dataclass(frozen=True)
class BillImage:
    name: str
    data: bytes  # normalized PNG/JPEG bytes
    mime: str = "image/jpeg"


@dataclass
class Extraction:
    source: str
    fields: dict
    provider: str
    note: str = ""


class ProviderUnavailable(Exception):
    """Provider cannot accept additional requests during the current run."""


@dataclass
class Provider:
    name: str
    extract: Callable[[list[BillImage]], str]
    batch_size: int = 2
    max_requests: int = 20


def clean_text(value) -> str:
    if value is None or isinstance(value, (bool, dict, list)):
        return ""
    text = str(value).strip()
    return "" if text.lower() in UNKNOWN else text[:500]


def decimal_value(value, *, maximum=MAX_AMOUNT):
    if value is None or isinstance(value, bool):
        return None
    try:
        text = str(value).strip().replace(",", "")
        result = Decimal(text)
        if result.is_finite() and 0 <= result <= maximum:
            return result
    except (InvalidOperation, ValueError):
        pass
    return None


def money(value):
    number = decimal_value(value)
    if number is None:
        return None
    return number.quantize(MONEY, rounding=ROUND_HALF_UP)


def quantity(value):
    number = decimal_value(value, maximum=Decimal("100000"))
    return int(number) if number is not None and number > 0 and number == number.to_integral_value() else None


def clean_date(value):
    if isinstance(value, (date, datetime)):
        return value.strftime("%d.%m.%Y")
    text = clean_text(value)
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%y", "%d/%m/%y", "%d-%m-%y"):
        try:
            return datetime.strptime(text, fmt).strftime("%d.%m.%Y")
        except ValueError:
            continue
    return text  # Keep invalid input available for human correction.


def normalize(fields: dict) -> dict:
    row = {key: clean_text(fields.get(key)) for key in TEXT_FIELDS}
    row["Date"] = clean_date(fields.get("Date"))
    row["QTY"] = quantity(fields.get("QTY"))
    row["TOTAL IN AED"] = money(fields.get("TOTAL IN AED"))
    for field in EVIDENCE_FIELDS:
        row[field] = money(fields.get(field))
    return row


def problems(fields: dict) -> list[str]:
    row = normalize(fields)
    errors = []
    if not re.fullmatch(r"[0-9]{1,18}", row["S.NO."]):
        errors.append("Bill number missing or not numeric")
    try:
        datetime.strptime(row["Date"], "%d.%m.%Y")
    except ValueError:
        errors.append("Date missing or invalid")
    for field in ("Emirate", "Flat Number", "DESCRIPTION"):
        if not row[field]:
            errors.append(f"{field} missing")
    if row["QTY"] is None:
        errors.append("Quantity must be a positive whole number")
    if row["TOTAL IN AED"] is None:
        errors.append("Subtotal missing or invalid")
    else:
        subtotal = row["TOTAL IN AED"]
        expected_vat = (subtotal * VAT_RATE).quantize(MONEY, rounding=ROUND_HALF_UP)
        expected_net = subtotal + expected_vat
        for field, expected in zip(EVIDENCE_FIELDS, (expected_vat, expected_net)):
            if row[field] is not None and row[field] != expected:
                errors.append(f"{field} differs from calculated amount")
    return errors


def calculate(fields: dict) -> dict:
    row = normalize(fields)
    subtotal = row["TOTAL IN AED"]
    # Preserve the original shop spreadsheet: UNIT PRICE mirrors subtotal.
    row["UNIT PRICE"] = subtotal
    vat = (subtotal * VAT_RATE).quantize(MONEY, rounding=ROUND_HALF_UP) if subtotal is not None else None
    row["5% VAT"] = vat
    row["TOTAL IN COST"] = subtotal + vat if subtotal is not None else None
    return row


def parse_response(text: str, expected: int) -> list[dict]:
    """Require one correctly indexed response per submitted image."""
    if not isinstance(text, str):
        raise ValueError("Empty model response")
    text = text.strip()
    text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.I)
    raw = json.loads(text)
    if not isinstance(raw, list) or len(raw) != expected:
        raise ValueError("Response count does not match image count")
    result = {}
    for row in raw:
        if not isinstance(row, dict):
            raise ValueError("Response must contain objects")
        index = row.get("image_index")
        if type(index) is not int or index not in range(1, expected + 1) or index in result:
            raise ValueError("Missing or duplicate image index")
        result[index] = normalize(row)
    return [result[i] for i in range(1, expected + 1)]


def extract_bills(images: list[BillImage], providers: Iterable[Provider],
                  progress: Callable[[str, int, int], None] | None = None) -> list[Extraction]:
    """Route incomplete/failed images through the next available provider.

    Output is exactly one row per input, even when all providers fail.
    A more complete partial result is retained rather than replaced by a worse one.
    """
    rows = [Extraction(image.name, normalize({}), "None", "Not extracted") for image in images]
    pending = list(range(len(images)))
    for provider in providers:
        if not pending:
            break
        work = list(pending)
        step = max(1, provider.batch_size)
        for request, offset in enumerate(range(0, len(work), step), start=1):
            if request > provider.max_requests:
                break
            batch = work[offset:offset + step]
            if progress:
                progress(provider.name, len(images) - len(pending), len(images))
            try:
                response = parse_response(provider.extract([images[i] for i in batch]), len(batch))
            except ProviderUnavailable:
                for index in pending:
                    if rows[index].provider == "None":
                        rows[index].note = f"{provider.name} unavailable; awaiting review"
                break
            except Exception:
                # Don't expose provider errors, potentially containing secrets or private data.
                for index in batch:
                    if rows[index].provider == "None":
                        rows[index].note = f"{provider.name} response failed validation"
                continue
            for index, fields in zip(batch, response):
                issues = problems(fields)
                if rows[index].provider == "None" or len(issues) < len(problems(rows[index].fields)):
                    rows[index] = Extraction(images[index].name, fields, provider.name,
                                             "; ".join(issues))
                if not issues:
                    pending.remove(index)
    if progress:
        progress("Review", len(images) - len(pending), len(images))
    return rows


def review_rows(extractions: Iterable[Extraction]) -> list[dict]:
    rows = []
    for item in extractions:
        fields = calculate(item.fields)
        issues = problems(fields)
        rows.append({"Source file": item.source, "Provider": item.provider, **fields,
                     "Status": "Needs review" if issues else "Ready",
                     "Review notes": "; ".join(issues)})
    counts = {}
    for row in rows:
        number = row["S.NO."]
        if number:
            # Treat leading zero variants as the same identifier.
            key = str(int(number)) if re.fullmatch(r"[0-9]{1,18}", number) else number
            counts[key] = counts.get(key, 0) + 1
    for row in rows:
        number = row["S.NO."]
        key = str(int(number)) if re.fullmatch(r"[0-9]{1,18}", number) else number
        if number and counts[key] > 1:
            row["Status"] = "Needs review"
            row["Review notes"] = "; ".join(filter(None, [row["Review notes"], "Duplicate bill number"]))
    return rows


def totals(rows: Iterable[dict]) -> dict:
    ready = [row for row in rows if row["Status"] == "Ready"]
    return {field: sum((r[field] for r in ready), Decimal("0.00"))
            for field in ("UNIT PRICE", "TOTAL IN AED", "5% VAT", "TOTAL IN COST")}


def safe_cell(cell, value):
    """Treat extracted text as literal data, never an Excel formula."""
    if isinstance(value, Decimal):
        cell.value = float(value)
        cell.number_format = '#,##0.00'
    else:
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"


def style_sheet(ws):
    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = False
    border = Border(bottom=Side(style="thin", color="E2E8F0"))
    for cell in ws[1]:
        cell.fill = PatternFill("solid", fgColor="163A45")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 27
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            cell.border = border
            if cell.row % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F0F6F5")
    for col_idx in range(1, ws.max_column + 1):
        width = max(len(str(c.value or "")) for c in ws[get_column_letter(col_idx)])
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(width + 3, 13), 46)


def export_xlsx(rows: list[dict]) -> bytes:
    """Ready bills populate the original sheet; flagged bills remain visible in Review."""
    book = Workbook()
    main = book.active
    main.title = "Monthly Bills"
    main.append(EXPORT_FIELDS)
    ready = sorted((row for row in rows if row["Status"] == "Ready"), key=lambda row: int(row["S.NO."]))
    for index, row in enumerate(ready, 2):
        for col, field in enumerate(EXPORT_FIELDS, 1):
            safe_cell(main.cell(index, col), row.get(field))
    total_row = len(ready) + 2
    sums = totals(rows)
    for col, field in enumerate(EXPORT_FIELDS, 1):
        safe_cell(main.cell(total_row, col), "TOTAL" if field == "DESCRIPTION" else sums.get(field))
    style_sheet(main)
    main.auto_filter.ref = f"A1:J{len(ready) + 1}"
    for cell in main[total_row]:
        cell.fill = PatternFill("solid", fgColor="CDEAE2")
        cell.font = Font(bold=True, color="163A45")

    review = book.create_sheet("Review")
    review_fields = ("Source file", "Provider", *EXPORT_FIELDS, "Status", "Review notes", *EVIDENCE_FIELDS)
    review.append(review_fields)
    for index, row in enumerate((r for r in rows if r["Status"] != "Ready"), 2):
        for col, field in enumerate(review_fields, 1):
            safe_cell(review.cell(index, col), row.get(field))
    style_sheet(review)
    review.auto_filter.ref = review.dimensions

    audit = book.create_sheet("Extraction Log")
    audit_fields = ("Source file", "Provider", "S.NO.", "Status", "Review notes", *EVIDENCE_FIELDS)
    audit.append(audit_fields)
    for index, row in enumerate(rows, 2):
        for col, field in enumerate(audit_fields, 1):
            safe_cell(audit.cell(index, col), row.get(field))
    style_sheet(audit)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
