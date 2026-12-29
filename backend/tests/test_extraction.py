"""Unit tests for invoice text/OCR extraction, parsing, validation and LLM guards."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.core.config import get_settings
from app.llm.ollama_client import LLMUnavailableError
from app.services import extraction_service as ex
from app.services.extraction_service import ExtractionError, ExtractionResult
from app.utils.synthetic import SyntheticInvoice, make_jpg, make_png, make_scanned_pdf, make_text_pdf

SAMPLE_TEXT = """INVOICE
Vendor: Acme Industrial Supplies Inc.
Vendor Tax ID: US-94-1234567
Invoice Number: INV-2026-0042
Invoice Date: 2026-03-12
Due Date: 2026-04-11
Purchase Order: PO-2026-1001
Currency: USD

Description | Qty | Unit Price | Amount
Industrial Bearings | 10 | 25.00 | 250.00
Steel Fasteners Kit | 20 | 12.50 | 250.00

Subtotal: 500.00
Tax (10%): 50.00
Total Amount: 550.00
"""


class FakeLLM:
    """Fake local LLM client for tests."""

    def __init__(self, response: dict[str, Any] | None = None, *, available: bool = True, fail: bool = False) -> None:
        self.response = response or {}
        self.available = available
        self.fail = fail
        self.calls: list[tuple[list[str], str]] = []

    def is_available(self) -> bool:
        return self.available

    def extract_invoice_fields(self, *, text: str, fields: list[str]) -> dict[str, Any]:
        self.calls.append((list(fields), text))
        if self.fail:
            raise LLMUnavailableError("offline")
        return self.response


# ---------------------------------------------------------------------------
# Text layer + OCR
# ---------------------------------------------------------------------------


def test_digital_pdf_uses_text_layer_not_ocr() -> None:
    outcome = ex.extract_invoice(make_text_pdf(SyntheticInvoice()), mime_type="application/pdf", llm_client=None)
    assert outcome.extraction.method == "pdf_text"
    assert outcome.extraction.ocr_pages == []
    assert outcome.extraction.page_count == 1
    result = outcome.result
    assert result.invoice_number == "INV-2026-0042"
    assert result.invoice_date == date(2026, 3, 12)
    assert result.due_date == date(2026, 4, 11)
    assert result.vendor_name == "Acme Industrial Supplies Inc"
    assert result.vendor_tax_id == "US-94-1234567"
    assert result.po_number == "PO-2026-1001"
    assert result.currency == "USD"
    assert result.subtotal == Decimal("500.00")
    assert result.tax_amount == Decimal("50.00")
    assert result.total_amount == Decimal("550.00")
    assert [(i.description, i.quantity, i.unit_price, i.line_total) for i in result.line_items] == [
        ("Industrial Bearings", Decimal("10"), Decimal("25.00"), Decimal("250.00")),
        ("Steel Fasteners Kit", Decimal("20"), Decimal("12.50"), Decimal("250.00")),
    ]
    assert outcome.issues == []
    assert result.confidence == 100.0


def test_scanned_pdf_falls_back_to_ocr() -> None:
    outcome = ex.extract_invoice(make_scanned_pdf(SyntheticInvoice()), mime_type="application/pdf", llm_client=None)
    assert outcome.extraction.method == "ocr"
    assert outcome.extraction.ocr_pages == [0]
    assert outcome.result.invoice_number == "INV-2026-0042"
    assert outcome.result.total_amount == Decimal("550.00")
    assert len(outcome.result.line_items) == 2


def test_png_scan_is_processed_with_ocr() -> None:
    outcome = ex.extract_invoice(make_png(SyntheticInvoice()), mime_type="image/png", llm_client=None)
    assert outcome.extraction.method == "ocr"
    result = outcome.result
    assert result.vendor_tax_id == "US-94-1234567"
    assert result.subtotal == Decimal("500.00")
    assert result.total_amount == Decimal("550.00")
    assert result.line_items[0].description == "Industrial Bearings"


def test_jpg_scan_is_processed_with_ocr() -> None:
    outcome = ex.extract_invoice(make_jpg(SyntheticInvoice()), mime_type="image/jpeg", llm_client=None)
    assert outcome.extraction.method == "ocr"
    assert outcome.result.invoice_number == "INV-2026-0042"
    assert outcome.result.total_amount == Decimal("550.00")


def test_blank_pdf_raises_extraction_error() -> None:
    import pymupdf

    document = pymupdf.open()
    document.new_page()
    data = document.tobytes()
    document.close()
    with pytest.raises(ExtractionError) as exc_info:
        ex.extract_invoice(data, mime_type="application/pdf", llm_client=None)
    assert exc_info.value.code == "no_text"


# ---------------------------------------------------------------------------
# Pattern parsing
# ---------------------------------------------------------------------------


def test_parse_sample_text_with_pipe_table() -> None:
    result = ex.parse_invoice_text(SAMPLE_TEXT)
    assert result.invoice_number == "INV-2026-0042"
    assert result.field_sources["invoice_number"] == "pattern"
    assert result.field_sources["total_amount"] == "pattern"
    assert len(result.line_items) == 2
    assert result.line_items[1].line_total == Decimal("250.00")
    issues = ex.normalize_extraction(result)
    assert issues == []


def test_parse_whitespace_table_and_single_space_rows() -> None:
    text = "\n".join(
        [
            "Vendor: Beta Parts Ltd",
            "Invoice Number: BETA-7788",
            "Invoice Date: 05 Jan 2026",
            "Description    Qty    Unit Price    Amount",
            "1  Copper Tubing 10 15.50 155.00",
            "2  Sealing Rings   5   4.00   20.00",
            "Subtotal: 175.00",
            "VAT: 17.50",
            "Total: 192.50",
        ]
    )
    result = ex.parse_invoice_text(text)
    assert result.invoice_number == "BETA-7788"
    assert result.invoice_date == date(2026, 1, 5)
    assert result.vendor_name == "Beta Parts Ltd"
    assert [item.description for item in result.line_items] == ["Copper Tubing", "Sealing Rings"]
    assert result.line_items[0].quantity == Decimal("10")
    assert result.subtotal == Decimal("175.00")
    assert result.tax_amount == Decimal("17.50")
    assert result.total_amount == Decimal("192.50")
    ex.normalize_extraction(result)
    assert result.currency == "USD"  # default when no currency is printed


def test_parse_money_with_symbols_and_commas() -> None:
    text = "\n".join(
        [
            "Vendor: Gamma GmbH",
            "Invoice No: G-2026-1",
            "Invoice Date: 2026-02-01",
            "Currency: EUR",
            "Total Amount: € 1,234.56",
        ]
    )
    result = ex.parse_invoice_text(text)
    assert result.total_amount == Decimal("1234.56")
    assert result.currency == "EUR"
    issues = ex.normalize_extraction(result)
    assert result.subtotal == Decimal("1234.56")  # derived from total
    assert {i["code"] for i in issues} >= {"missing_subtotal", "missing_tax"}


def test_ambiguous_numeric_date_is_flagged() -> None:
    text = "Invoice Number: X-1\nInvoice Date: 03/04/2026\nTotal Amount: 10.00\nVendor: V Ltd"
    result = ex.parse_invoice_text(text)
    assert result.invoice_date == date(2026, 3, 4)  # month-first default
    assert "invoice_date" in result.ambiguous_fields
    ex.normalize_extraction(result)
    assert result.confidence < 100


def test_date_with_day_greater_than_twelve_is_day_first() -> None:
    parsed, ambiguous = ex.parse_date_value("25/03/2026")
    assert parsed == date(2026, 3, 25)
    assert ambiguous is False


def test_tax_id_is_not_confused_with_tax_amount() -> None:
    text = "Vendor: Delta Co\nTax ID: DE-99887766\nInvoice Number: D-1\nInvoice Date: 2026-01-01\nTotal Amount: 100.00"
    result = ex.parse_invoice_text(text)
    assert result.vendor_tax_id == "DE-99887766"
    assert result.tax_amount is None


def test_po_number_without_digits_is_ignored() -> None:
    result = ex.parse_invoice_text("Purchase Order: None\nInvoice Number: N-1\nInvoice Date: 2026-01-01\nVendor: A Co\nTotal Amount: 5.00")
    assert result.po_number is None


def test_parse_line_items_stops_at_totals_section() -> None:
    text = "\n".join(
        [
            "Description | Qty | Unit Price | Amount",
            "Widget | 2 | 10.00 | 20.00",
            "Gadget | 1 | 30.00 | 30.00",
            "Subtotal: 50.00",
            "Total Amount: 50.00",
            "Thank you for your business",
        ]
    )
    result = ex.parse_invoice_text(text)
    assert [item.description for item in result.line_items] == ["Widget", "Gadget"]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _base_result(**overrides: Any) -> ExtractionResult:
    result = ExtractionResult(
        invoice_number="INV-1",
        invoice_date=date(2026, 3, 12),
        vendor_name="Acme Ltd",
        subtotal=Decimal("100.00"),
        tax_amount=Decimal("10.00"),
        total_amount=Decimal("110.00"),
        currency="USD",
        line_items=[ex.ExtractedLineItem(description="Widget", quantity=Decimal("4"), unit_price=Decimal("25.00"), line_total=Decimal("100.00"), line_number=1)],
    )
    for key, value in overrides.items():
        setattr(result, key, value)
    return result


def test_valid_result_has_no_issues() -> None:
    assert ex.normalize_extraction(_base_result()) == []


def test_decimal_precision_does_not_false_positive() -> None:
    # 0.10 + 0.20 must equal 0.30 exactly with Decimal.
    result = _base_result(subtotal=Decimal("0.10"), tax_amount=Decimal("0.20"), total_amount=Decimal("0.30"), line_items=[])
    assert ex.normalize_extraction(result) == []


def test_arithmetic_mismatch_is_detected_with_expected_value() -> None:
    result = _base_result(total_amount=Decimal("120.00"))
    issues = ex.normalize_extraction(result)
    mismatch = [i for i in issues if i["code"] == "arithmetic_total_mismatch"]
    assert mismatch and mismatch[0]["observed"] == "120.00" and mismatch[0]["expected"] == "110.00"


def test_line_sum_mismatch_is_detected() -> None:
    result = _base_result(subtotal=Decimal("90.00"), total_amount=Decimal("100.00"))
    issues = ex.normalize_extraction(result)
    assert "line_sum_mismatch" in {i["code"] for i in issues}


def test_line_calculation_mismatch_is_detected() -> None:
    result = _base_result(
        line_items=[ex.ExtractedLineItem(description="Widget", quantity=Decimal("4"), unit_price=Decimal("25.00"), line_total=Decimal("110.00"), line_number=1)]
    )
    issues = ex.normalize_extraction(result)
    assert "line_calculation_mismatch" in {i["code"] for i in issues}


def test_due_date_before_invoice_date_is_invalid_and_not_stored() -> None:
    result = _base_result(due_date=date(2026, 3, 1))
    issues = ex.normalize_extraction(result)
    assert "invalid_due_date" in {i["code"] for i in issues}
    assert result.due_date is None


def test_missing_required_fields_are_reported() -> None:
    result = ExtractionResult()
    issues = ex.normalize_extraction(result)
    codes = {i["code"] for i in issues}
    assert {"missing_invoice_number", "missing_invoice_date", "missing_vendor_name", "missing_total_amount"} <= codes
    assert result.confidence == 0.0


def test_invalid_line_quantity_is_rejected() -> None:
    result = _base_result(
        line_items=[ex.ExtractedLineItem(description="Bad line", quantity=Decimal("0"), unit_price=Decimal("25.00"), line_total=Decimal("0.00"), line_number=1)]
    )
    issues = ex.normalize_extraction(result)
    assert "invalid_line_quantity" in {i["code"] for i in issues}
    assert result.line_items == []


# ---------------------------------------------------------------------------
# Optional LLM assistance: every value is validated
# ---------------------------------------------------------------------------


def _text_missing_total() -> str:
    return SAMPLE_TEXT.replace("Total Amount: 550.00", "Amount Payable: 550.00")


def test_llm_fills_missing_field_only_with_valid_value() -> None:
    client = FakeLLM({"total_amount": "550.00", "invoice_number": "FAKE-999"})
    result = ex.parse_invoice_text(_text_missing_total())
    assert result.total_amount is None and result.invoice_number == "INV-2026-0042"
    accepted = ex.assist_with_llm(result, llm_client=client, raw_text=result.raw_text)  # type: ignore[arg-type]
    assert accepted == ["total_amount"]
    assert result.total_amount == Decimal("550.00")
    assert result.field_sources["total_amount"] == "llm_validated"
    # Already-found fields are never requested or overwritten.
    assert client.calls[0][0] == ["total_amount"]
    assert result.invoice_number == "INV-2026-0042"


def test_llm_values_that_fail_validation_are_rejected() -> None:
    client = FakeLLM(
        {
            "total_amount": "five hundred dollars",
            "invoice_number": "not valid!!",
            "vendor_name": "123",
            "invoice_date": "sometime in March",
            "currency": "XYZ",
            "po_number": "abc",
            "vendor_tax_id": "!",
        }
    )
    result = ex.parse_invoice_text(_text_missing_total().replace("Vendor Tax ID: US-94-1234567\n", "").replace("Purchase Order: PO-2026-1001\n", ""))
    accepted = ex.assist_with_llm(result, llm_client=client, raw_text=result.raw_text)  # type: ignore[arg-type]
    assert accepted == []
    assert result.total_amount is None
    assert any("rejected by validation" in warning for warning in result.warnings)


def test_llm_numeric_validation_accepts_plain_decimals_only() -> None:
    assert ex.validate_llm_value("total_amount", "1,234.50") == Decimal("1234.50")
    assert ex.validate_llm_value("total_amount", "1e5") is None
    assert ex.validate_llm_value("total_amount", "12.345") is None
    assert ex.validate_llm_value("total_amount", True) is None
    assert ex.validate_llm_value("total_amount", "12.34 USD") is None
    assert ex.validate_llm_value("invoice_date", "2026-03-12") == date(2026, 3, 12)
    assert ex.validate_llm_value("currency", "eur") == "EUR"
    assert ex.validate_llm_value("currency", "BTC") is None


def test_llm_is_not_called_when_fields_are_complete() -> None:
    client = FakeLLM({"total_amount": "999.00"})
    outcome = ex.extract_invoice(make_text_pdf(SyntheticInvoice()), mime_type="application/pdf", llm_client=client)
    assert client.calls == []
    assert outcome.llm_fields_used == []
    assert outcome.result.field_sources["total_amount"] == "pattern"


def test_llm_failure_does_not_break_extraction() -> None:
    client = FakeLLM(fail=True)
    result = ex.parse_invoice_text(_text_missing_total())
    accepted = ex.assist_with_llm(result, llm_client=client, raw_text=result.raw_text)  # type: ignore[arg-type]
    assert accepted == []
    assert result.total_amount is None
    assert any("LLM assistance was unavailable" in warning for warning in result.warnings)


def test_llm_unavailable_client_is_skipped() -> None:
    client = FakeLLM({"total_amount": "550.00"}, available=False)
    result = ex.parse_invoice_text(_text_missing_total())
    assert ex.assist_with_llm(result, llm_client=client, raw_text=result.raw_text) == []  # type: ignore[arg-type]
    assert result.total_amount is None


def test_llm_validated_amount_is_recomputed_by_deterministic_validation() -> None:
    # LLM supplies a total that contradicts subtotal + tax: validation must still flag it.
    client = FakeLLM({"total_amount": "999.00"})
    outcome = ex.extract_invoice(make_text_pdf(SyntheticInvoice(total="999.00")), mime_type="application/pdf", llm_client=client)
    # Deterministic pattern accepts the printed 999.00; the arithmetic check flags it.
    assert outcome.result.total_amount == Decimal("999.00")
    assert "arithmetic_total_mismatch" in {item["code"] for item in outcome.issues}
