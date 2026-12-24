from decimal import Decimal
from io import BytesIO
import json

import pytest
from openpyxl import load_workbook
from PIL import Image

from bill_core import (
    BillImage, Extraction, Provider, ProviderUnavailable, calculate, export_xlsx,
    extract_bills, normalize, parse_response, problems, review_rows, totals,
)
from demo import SAMPLES, sample_image, sample_results
from providers import prepare_image, make_providers


def response(*samples):
    return json.dumps([{"image_index": i, **row} for i, row in enumerate(samples, 1)])


def test_rounding_and_legacy_unit_price():
    row = calculate({**SAMPLES[0], "TOTAL IN AED": "100.10"})
    assert row["UNIT PRICE"] == Decimal("100.10")
    assert row["5% VAT"] == Decimal("5.01")
    assert row["TOTAL IN COST"] == Decimal("105.11")


def test_unknown_amount_not_zero():
    row = calculate({**SAMPLES[0], "TOTAL IN AED": "UNKNOWN"})
    assert row["TOTAL IN AED"] is None
    assert row["5% VAT"] is None
    assert row["TOTAL IN COST"] is None
    assert "Subtotal missing or invalid" in problems(row)


@pytest.mark.parametrize("invalid", ["nan", "-12", "infinity", {}, True, None])
def test_invalid_money(invalid):
    assert normalize({"TOTAL IN AED": invalid})["TOTAL IN AED"] is None


@pytest.mark.parametrize("qty", [0, -1, 1.5, "unknown", "NaN"])
def test_invalid_quantity(qty):
    assert normalize({"QTY": qty})["QTY"] is None


def test_indexed_response_restores_order():
    raw = json.dumps([{"image_index": 2, **SAMPLES[1]}, {"image_index": 1, **SAMPLES[0]}])
    assert [x["S.NO."] for x in parse_response(raw, 2)] == ["6101", "6102"]


@pytest.mark.parametrize("raw", [
    "garbage",
    '{"image_index":1}',
    '[{"image_index":1}]',
    '[{"image_index":1},{"image_index":1}]',
    '[{"image_index":true},{"image_index":2}]',
    '[{"image_index":0},{"image_index":2}]',
])
def test_malformed_batch_rejected(raw):
    with pytest.raises(ValueError):
        parse_response(raw, 2)


def test_fenced_json_accepted():
    assert parse_response("```json\n" + response(SAMPLES[0]) + "\n```", 1)[0]["S.NO."] == "6101"


def test_missing_batch_row_does_not_disappear():
    imgs = [BillImage("same.jpg", b"a"), BillImage("same.jpg", b"b")]
    bad = Provider("bad", lambda batch: response(SAMPLES[0]))
    good = Provider("good", lambda batch: response(*SAMPLES[:2]))
    rows = extract_bills(imgs, [bad, good])
    assert len(rows) == 2
    assert all(r.provider == "good" for r in rows)
    assert [r.fields["S.NO."] for r in rows] == ["6101", "6102"]


def test_partial_response_routes_only_incomplete_bill():
    imgs = [BillImage("a.jpg", b"a"), BillImage("b.jpg", b"b")]
    incomplete = {**SAMPLES[1], "TOTAL IN AED": None}
    first = Provider("primary", lambda imgs: response(SAMPLES[0], incomplete))
    calls = []
    def second(files):
        calls.extend(item.name for item in files)
        return response(SAMPLES[1])
    rows = extract_bills(imgs, [first, Provider("fallback", second, 1)])
    assert calls == ["b.jpg"]
    assert [r.provider for r in rows] == ["primary", "fallback"]


def test_rate_limit_stops_provider_and_preserves_output():
    imgs = [BillImage(str(i), b"image") for i in range(3)]
    calls = []
    def unavailable(batch):
        calls.append(batch)
        raise ProviderUnavailable("429")
    rows = extract_bills(imgs, [Provider("limited", unavailable, 1)])
    assert len(calls) == 1
    assert len(rows) == 3
    assert all(r["Status"] == "Needs review" for r in review_rows(rows))


def test_request_budget_routes_remaining():
    imgs = [BillImage(str(i), b"image") for i in range(2)]
    calls = []
    def primary(batch):
        calls.append(batch[0].name)
        return response(SAMPLES[0])
    rows = extract_bills(imgs, [Provider("primary", primary, 1, 1),
                               Provider("fallback", lambda b: response(SAMPLES[1]), 1)])
    assert calls == ["0"]
    assert [r.provider for r in rows] == ["primary", "fallback"]


def test_worse_fallback_does_not_erase_partial_result():
    imgs = [BillImage("a", b"image")]
    rows = extract_bills(imgs, [Provider("primary", lambda _: response({**SAMPLES[0], "TOTAL IN AED": None})),
                               Provider("worse", lambda _: response({}))])
    assert rows[0].provider == "primary"
    assert rows[0].fields["S.NO."] == "6101"


def test_duplicate_bill_ids_are_flagged():
    rows = review_rows([Extraction("a", SAMPLES[0], "a"),
                        Extraction("b", {**SAMPLES[0], "S.NO.": "06101"}, "b")])
    assert all(r["Status"] == "Needs review" for r in rows)
    assert totals(rows)["TOTAL IN COST"] == 0


def test_workbook_ready_rows_review_log_and_sort():
    rows = review_rows(list(reversed(sample_results())))
    book = load_workbook(BytesIO(export_xlsx(rows)))
    assert book.sheetnames == ["Monthly Bills", "Review", "Extraction Log"]
    main = book["Monthly Bills"]
    assert main["A2"].value == "6101"
    assert main["A3"].value == "6102"
    assert main["J4"].value == 525.0
    assert book["Review"]["A2"].value == "sample_bill_6103.png"
    assert book["Review"]["J2"].value is None
    assert book["Extraction Log"].max_row == 4


def test_formula_injection_is_literal():
    rows = review_rows([Extraction("=HYPERLINK(1)", {**SAMPLES[0], "DESCRIPTION": "=1+2"}, "demo")])
    book = load_workbook(BytesIO(export_xlsx(rows)))
    assert book["Monthly Bills"]["E2"].data_type == "s"
    assert book["Monthly Bills"]["E2"].value == "=1+2"
    assert book["Extraction Log"]["A2"].data_type == "s"


def test_correcting_sample_completes_all_rows():
    sample = sample_results()
    sample[-1].fields["TOTAL IN AED"] = 150
    rows = review_rows(sample)
    assert all(row["Status"] == "Ready" for row in rows)
    assert totals(rows)["TOTAL IN COST"] == Decimal("682.50")


def test_synthetic_invoice_is_valid_and_normalized():
    raw = sample_image(SAMPLES[0])
    prepared = prepare_image("receipt.png", raw)
    with Image.open(BytesIO(prepared.data)) as image:
        assert image.format == "JPEG"
        assert image.width == 810
    assert prepared.mime == "image/jpeg"


def test_bad_image_rejected():
    with pytest.raises(Exception):
        prepare_image("fake.png", b"Not an image")


def test_no_key_no_provider():
    assert make_providers({}) == []


def test_provider_selection():
    providers = make_providers({"GROQ_API_KEY": "dummy"})
    assert [p.name for p in providers] == ["Groq"]
