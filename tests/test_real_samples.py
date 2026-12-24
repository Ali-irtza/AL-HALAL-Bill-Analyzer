"""Offline checks against manually inspected, redacted originals (not OCR predictions)."""
from datetime import date
from decimal import Decimal
from pathlib import Path
import json

from PIL import Image
import pytest

from bill_core import Extraction, calculate, clean_date, problems, review_rows, totals
from demo import SAMPLES
from providers import prepare_image, prompt

ROOT = Path(__file__).resolve().parents[1] / "samples"
REFERENCES = json.loads((ROOT / "reference.json").read_text())


@pytest.mark.parametrize("reference", REFERENCES, ids=[r["image"] for r in REFERENCES])
def test_reference_bill_arithmetic_and_redaction(reference):
    image_path = ROOT / "redacted" / reference["image"]
    with Image.open(image_path) as image:
        assert image.format == "JPEG"
        assert not image.getexif()
    assert prepare_image(image_path.name, image_path.read_bytes()).mime == "image/jpeg"
    row = calculate(reference)
    assert row["5% VAT"] == Decimal(str(reference["Reported VAT"]))
    assert row["TOTAL IN COST"] == Decimal(str(reference["Reported net total"]))
    assert row["S.NO."] == row["Date"] == row["Flat Number"] == ""
    issues = problems(reference)
    assert "Bill number missing or not numeric" in issues
    assert not any("differs" in issue for issue in issues)
    reviewed = review_rows([Extraction(image_path.name, reference, "Manual reference")])
    assert reviewed[0]["Status"] == "Needs review"
    assert totals(reviewed)["TOTAL IN COST"] == 0


@pytest.mark.parametrize("field,value", [("Reported VAT", 8), ("Reported net total", 180)])
def test_reported_amount_mismatch_requires_review(field, value):
    fields = {**SAMPLES[0], "Reported VAT": 9, "Reported net total": 189, field: value}
    rows = review_rows([Extraction("bill.jpg", fields, "Mock vision")])
    assert rows[0]["Status"] == "Needs review"
    assert field + " differs from calculated amount" in rows[0]["Review notes"]
    assert totals(rows)["TOTAL IN COST"] == 0


def test_handwritten_dates_and_prompt():
    assert clean_date("1-03-26") == "01.03.2026"
    assert clean_date("9-3-26") == "09.03.2026"
    assert "Reported VAT" in prompt(1) and "Net Total" in prompt(1)
    assert "TRN" in prompt(1) and "masked" in prompt(1)
