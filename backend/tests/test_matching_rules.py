"""Integration tests for PO matching and deterministic risk rules."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.models import Document, DocumentType, Invoice
from app.services import matching_service
from app.utils.synthetic import SyntheticInvoice, make_text_pdf
from tests.conftest import API
from tests.helpers import alert_rule_ids, alerts_by_rule, upload_and_fetch


def _upload(client: TestClient, actor: dict, upload_invoice, **overrides) -> dict:
    data = make_text_pdf(SyntheticInvoice(**overrides))
    document, invoice = upload_and_fetch(client, actor, upload_invoice, data, "invoice.pdf")
    assert document["status"] == "processed", document
    assert invoice is not None
    return invoice


def test_perfect_match_creates_no_alerts(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    po = create_po(admin, vendor["id"])

    invoice = _upload(client, admin, upload_invoice)

    assert invoice["status"] == "matched"
    assert invoice["match_status"] == "matched"
    assert invoice["alerts"] == []
    assert invoice["purchase_order_id"] == po["id"]
    assert invoice["items"][0]["purchase_order_item_id"] == po["items"][0]["id"]
    assert invoice["items"][1]["purchase_order_item_id"] == po["items"][1]["id"]
    summary = invoice["match_summary"]
    assert summary["po_number"] == "PO-2026-1001"
    assert summary["rules_triggered"] == []
    assert len(summary["line_matches"]) == 2
    assert summary["line_matches"][0]["description_similarity"] == 100.0
    assert summary["line_matches"][0]["quantity_difference"] == "0"
    assert summary["line_matches"][0]["unit_price_difference"] == "0"
    assert summary["totals"] == {
        "invoice_total": "550.00",
        "po_number": "PO-2026-1001",
        "po_total": "550.00",
        "other_invoices_total": "0.00",
        "remaining_before_invoice": "550.00",
        "amount_difference": "0.00",
    }
    assert invoice["matched_at"] is not None


def test_unit_price_variance_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])

    invoice = _upload(
        client,
        admin,
        upload_invoice,
        items=[("Industrial Bearings", "10", "28.00", "280.00"), ("Steel Fasteners Kit", "20", "12.50", "250.00")],
        subtotal="530.00",
        tax="53.00",
        total="583.00",
    )

    alerts = alerts_by_rule(invoice, "PO_UNIT_PRICE_VARIANCE")
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["category"] == "matching"
    assert alert["severity"] == "medium"
    assert alert["observed_value"] == "28 per unit"
    assert alert["expected_value"] == "25 per unit"
    assert alert["difference"] == "+3 per unit (12.00%)"
    assert "12.00%" in alert["explanation"]
    assert alert["evidence"] and alert["evidence"][0]["type"] == "invoice_item"
    assert alert["created_at"]
    assert invoice["match_status"] == "mismatched"
    assert invoice["status"] == "exception"
    # 583.00 vs remaining 550.00 on the PO.
    amount_alert = alerts_by_rule(invoice, "PO_AMOUNT_EXCEEDED")[0]
    assert amount_alert["observed_value"] == "583.00"
    assert amount_alert["expected_value"] == "550.00"
    assert amount_alert["difference"] == "+33.00"


def test_price_within_tolerance_produces_no_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    # 25.25 is 1% above 25.00: within the default 2% tolerance and <= 0.01 absolute? 0.25 > 0.01 but pct is within tolerance.
    invoice = _upload(
        client,
        admin,
        upload_invoice,
        items=[("Industrial Bearings", "10", "25.25", "252.50"), ("Steel Fasteners Kit", "20", "12.50", "250.00")],
        subtotal="502.50",
        tax="50.25",
        total="552.75",
    )
    assert "PO_UNIT_PRICE_VARIANCE" not in alert_rule_ids(invoice)
    assert "PO_AMOUNT_EXCEEDED" in alert_rule_ids(invoice)  # 552.75 > 550.00


def test_quantity_exceeded_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(
        client,
        admin,
        upload_invoice,
        items=[("Industrial Bearings", "12", "25.00", "300.00"), ("Steel Fasteners Kit", "20", "12.50", "250.00")],
        subtotal="550.00",
        tax="55.00",
        total="605.00",
    )
    alerts = alerts_by_rule(invoice, "PO_QUANTITY_EXCEEDED")
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "high"
    assert alerts[0]["observed_value"] == "12 units"
    assert alerts[0]["expected_value"] == "10 units ordered"
    assert alerts[0]["difference"] == "+2 units"


def test_arithmetic_total_mismatch_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(client, admin, upload_invoice, total="570.00")
    alerts = alerts_by_rule(invoice, "INV_ARITHMETIC_TOTAL")
    assert len(alerts) == 1
    assert alerts[0]["category"] == "internal_validation"
    assert alerts[0]["severity"] == "high"
    assert alerts[0]["observed_value"] == "570.00"
    assert alerts[0]["expected_value"] == "550.00"
    assert alerts[0]["difference"] == "+20.00"
    assert "500.00" in alerts[0]["explanation"] and "50.00" in alerts[0]["explanation"]
    assert "INV_LINE_SUM_MISMATCH" not in alert_rule_ids(invoice)
    assert "INV_LINE_CALC_MISMATCH" not in alert_rule_ids(invoice)


def test_line_sum_mismatch_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(client, admin, upload_invoice, subtotal="520.00", tax="52.00", total="572.00")
    alerts = alerts_by_rule(invoice, "INV_LINE_SUM_MISMATCH")
    assert len(alerts) == 1
    assert alerts[0]["observed_value"] == "520.00"
    assert alerts[0]["expected_value"] == "500.00"
    assert alerts[0]["difference"] == "+20.00"
    assert "INV_ARITHMETIC_TOTAL" not in alert_rule_ids(invoice)


def test_line_calculation_mismatch_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(
        client,
        admin,
        upload_invoice,
        items=[("Industrial Bearings", "10", "25.00", "260.00"), ("Steel Fasteners Kit", "20", "12.50", "250.00")],
        subtotal="510.00",
        tax="51.00",
        total="561.00",
    )
    alerts = alerts_by_rule(invoice, "INV_LINE_CALC_MISMATCH")
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "medium"
    assert alerts[0]["observed_value"] == "260.00"
    assert alerts[0]["expected_value"] == "250.00"
    assert alerts[0]["difference"] == "+10.00"
    assert "Line 1" in alerts[0]["explanation"]


def test_missing_po_alert(client: TestClient, register_org, create_vendor, upload_invoice) -> None:
    admin = register_org()
    create_vendor(admin)
    invoice = _upload(client, admin, upload_invoice)
    alerts = alerts_by_rule(invoice, "INV_MISSING_PO")
    assert len(alerts) == 1
    assert alerts[0]["category"] == "procurement"
    assert alerts[0]["observed_value"] == "purchase order PO-2026-1001"
    assert alerts[0]["expected_value"] == "an existing purchase order for this invoice"
    assert alerts[0]["difference"] == "no matching purchase order"
    assert invoice["match_status"] == "unmatched"
    assert invoice["status"] == "exception"
    assert invoice["purchase_order_id"] is None

    no_reference = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0200", po_number="")
    alert = alerts_by_rule(no_reference, "INV_MISSING_PO")[0]
    assert alert["observed_value"] == "no purchase order reference"


def test_po_vendor_mismatch_critical_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor_a = create_vendor(admin)
    create_po(admin, vendor_a["id"])
    create_vendor(admin, name="Zeta Trading LLC", code="V-ZETA", tax_id="US-11-2222222")

    invoice = _upload(client, admin, upload_invoice, vendor_name="Zeta Trading LLC", vendor_tax_id="US-11-2222222")
    alerts = alerts_by_rule(invoice, "PO_VENDOR_MISMATCH")
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "critical"
    assert alerts[0]["observed_value"] == "Zeta Trading LLC"
    assert alerts[0]["expected_value"] == "Acme Industrial Supplies Inc."
    assert alerts[0]["difference"] == "different vendors"
    # Line-level matching is skipped when the vendors differ.
    assert invoice["match_summary"]["line_matches"] == []
    assert invoice["match_status"] == "mismatched"


def test_vendor_tax_id_mismatch_alert(client: TestClient, register_org, create_vendor, upload_invoice) -> None:
    admin = register_org()
    create_vendor(admin)
    invoice = _upload(client, admin, upload_invoice, vendor_tax_id="US-00-9999999", po_number="")
    alerts = alerts_by_rule(invoice, "VENDOR_TAX_ID_MISMATCH")
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "high"
    assert alerts[0]["observed_value"] == "US-00-9999999"
    assert alerts[0]["expected_value"] == "US-94-1234567"
    assert alerts[0]["difference"] == "different tax IDs"


def test_vendor_name_mismatch_alert(client: TestClient, register_org, create_vendor, upload_invoice) -> None:
    admin = register_org()
    create_vendor(admin)
    # Same tax ID resolves the vendor master, but the printed name is different.
    invoice = _upload(client, admin, upload_invoice, vendor_name="Zeta Trading LLC", po_number="")
    alerts = alerts_by_rule(invoice, "VENDOR_NAME_MISMATCH")
    assert len(alerts) == 1
    assert alerts[0]["observed_value"] == "Zeta Trading LLC"
    assert alerts[0]["expected_value"] == "Acme Industrial Supplies Inc."
    assert "similarity (minimum 85%)" in alerts[0]["difference"]
    assert "VENDOR_TAX_ID_MISMATCH" not in alert_rule_ids(invoice)


def test_vendor_profile_change_alert_and_rule_disable(
    client: TestClient, register_org, create_vendor, create_po, upload_invoice
) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    changed = client.patch(
        f"{API}/vendors/{vendor['id']}",
        json={"bank_account": "999900001111"},
        headers=admin["headers"],
    )
    assert changed.status_code == 200

    invoice = _upload(client, admin, upload_invoice)
    alerts = alerts_by_rule(invoice, "VENDOR_PROFILE_RECENTLY_CHANGED")
    assert len(alerts) == 1
    assert alerts[0]["category"] == "vendor_profile"
    assert "bank_account" in alerts[0]["observed_value"]
    assert "****1111" in alerts[0]["observed_value"]
    assert "999900001111" not in str(alerts[0])  # full account number never appears
    assert "no vendor profile changes in the last 30 day(s)" == alerts[0]["expected_value"]
    assert alerts[0]["evidence"][0]["type"] == "vendor_profile_change"

    # Disable the rule: the same situation no longer raises an alert.
    disabled = client.patch(
        f"{API}/risk/rules/VENDOR_PROFILE_RECENTLY_CHANGED",
        json={"enabled": False},
        headers=admin["headers"],
    )
    assert disabled.status_code == 200
    second = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0300")
    assert "VENDOR_PROFILE_RECENTLY_CHANGED" not in alert_rule_ids(second)


def test_cumulative_po_amount_exceeded(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])

    first = _upload(client, admin, upload_invoice)
    assert first["alerts"] == []

    second = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0100", po_number="PO-2026-1001")
    alerts = alerts_by_rule(second, "PO_AMOUNT_EXCEEDED")
    assert len(alerts) == 1
    assert alerts[0]["observed_value"] == "550.00"
    assert alerts[0]["expected_value"] == "0.00"
    assert alerts[0]["difference"] == "+550.00"
    totals = second["match_summary"]["totals"]
    assert totals["other_invoices_total"] == "550.00"
    assert totals["remaining_before_invoice"] == "0.00"
    assert totals["po_total"] == "550.00"
    assert second["match_status"] == "mismatched"


def test_unmatched_invoice_line_alert(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(
        client,
        admin,
        upload_invoice,
        items=[
            ("Industrial Bearings", "10", "25.00", "250.00"),
            ("Steel Fasteners Kit", "20", "12.50", "250.00"),
            ("Hydraulic Pump Service", "1", "100.00", "100.00"),
        ],
        subtotal="600.00",
        tax="60.00",
        total="660.00",
    )
    alerts = alerts_by_rule(invoice, "PO_LINE_UNMATCHED")
    assert len(alerts) == 1
    assert "Hydraulic Pump Service" in alerts[0]["observed_value"]
    assert alerts[0]["expected_value"] == "a matching line on purchase order PO-2026-1001"
    assert alerts[0]["difference"] == "no matching line"
    assert invoice["items"][2]["purchase_order_item_id"] is None
    assert invoice["items"][0]["purchase_order_item_id"] is not None
    assert len(invoice["match_summary"]["unmatched_invoice_lines"]) == 1
    assert invoice["match_summary"]["unmatched_invoice_lines"][0]["invoice_line"] == 3


def test_exact_duplicate_invoice_number_alert(client: TestClient, register_org, create_vendor, upload_invoice) -> None:
    admin = register_org()
    create_vendor(admin)
    first = _upload(client, admin, upload_invoice)
    # Different PDF bytes (date changed) so the SHA-256 duplicate check does not block the upload.
    second = _upload(client, admin, upload_invoice, invoice_date="2026-03-13", due_date="2026-04-12", po_number="")

    alerts = alerts_by_rule(second, "INV_DUPLICATE_NUMBER_EXACT")
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["category"] == "duplicate"
    assert alert["severity"] == "high"
    assert alert["observed_value"] == "INV-2026-0042"
    assert "unique invoice number" in alert["expected_value"]
    assert "INV-2026-0042" in alert["difference"]
    evidence_ids = {item["id"] for item in alert["evidence"] if item["type"] == "invoice"}
    assert first["id"] in evidence_ids and second["id"] in evidence_ids
    assert "INV_DUPLICATE_NUMBER_FUZZY" not in alert_rule_ids(second)


def test_fuzzy_duplicate_invoice_number_alert(client: TestClient, register_org, create_vendor, upload_invoice) -> None:
    admin = register_org()
    create_vendor(admin)
    first = _upload(client, admin, upload_invoice)

    second = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0043", po_number="")
    alerts = alerts_by_rule(second, "INV_DUPLICATE_NUMBER_FUZZY")
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["observed_value"] == "INV-2026-0043"
    assert alert["expected_value"] == "INV-2026-0042"
    assert "% number similarity" in alert["difference"]
    assert "totals differ by 0.00" in alert["difference"]
    evidence_ids = {item["id"] for item in alert["evidence"] if item["type"] == "invoice"}
    assert first["id"] in evidence_ids and second["id"] in evidence_ids
    assert "INV_DUPLICATE_NUMBER_EXACT" not in alert_rule_ids(second)


def test_fuzzy_duplicate_is_not_flagged_when_amount_is_different(
    client: TestClient, register_org, create_vendor, upload_invoice
) -> None:
    admin = register_org()
    create_vendor(admin)
    _upload(client, admin, upload_invoice)
    second = _upload(
        client,
        admin,
        upload_invoice,
        invoice_number="INV-2026-0043",
        po_number="",
        items=[("Industrial Bearings", "10", "45.00", "450.00"), ("Steel Fasteners Kit", "20", "22.50", "450.00")],
        subtotal="900.00",
        tax_label="Tax (0%)",
        tax="0.00",
        total="900.00",
    )
    assert "INV_DUPLICATE_NUMBER_FUZZY" not in alert_rule_ids(second)
    assert "INV_DUPLICATE_NUMBER_EXACT" not in alert_rule_ids(second)


def test_fuzzy_duplicate_is_not_flagged_for_unrelated_numbers(
    client: TestClient, register_org, create_vendor, upload_invoice
) -> None:
    admin = register_org()
    create_vendor(admin)
    _upload(client, admin, upload_invoice)
    second = _upload(client, admin, upload_invoice, invoice_number="ZZ-9999-0001", po_number="")
    assert "INV_DUPLICATE_NUMBER_FUZZY" not in alert_rule_ids(second)


def test_duplicate_document_rule_detects_same_sha256_on_another_invoice(
    client: TestClient, register_org, create_vendor, db_session
) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    data = make_text_pdf(SyntheticInvoice())
    response = client.post(
        f"{API}/invoices/upload",
        files={"file": ("original.pdf", data, "application/pdf")},
        headers=admin["headers"],
    )
    assert response.status_code == 202
    document_id = response.json()["document"]["id"]
    document = db_session.get(Document, uuid.UUID(document_id))
    assert document is not None
    invoice_id = document.invoice_id
    assert invoice_id is not None
    original = db_session.get(Invoice, invoice_id)

    # Simulate a second invoice created from a copy of the same file (for example, imported earlier).
    other_invoice = Invoice(
        organization_id=original.organization_id,
        invoice_number="INV-2026-0042-COPY",
        vendor_id=vendor["id"],
        invoice_date=date(2026, 3, 12),
        currency="USD",
        subtotal=Decimal("500.00"),
        tax_amount=Decimal("50.00"),
        total_amount=Decimal("550.00"),
    )
    db_session.add(other_invoice)
    db_session.flush()
    clone_document = Document(
        organization_id=original.organization_id,
        invoice_id=other_invoice.id,
        title="copy.pdf",
        doc_type=DocumentType.INVOICE,
        original_filename="copy.pdf",
        mime_type="application/pdf",
        storage_key=f"orgs/{original.organization_id}/documents/{uuid.uuid4()}/original.pdf",
        checksum_sha256=document.checksum_sha256,
    )
    db_session.add(clone_document)
    db_session.flush()

    evaluation = matching_service.evaluate_invoice(db_session, invoice=original)
    assert "INV_DUPLICATE_DOCUMENT" in evaluation.rules_triggered
    db_session.refresh(original)
    assert "INV_DUPLICATE_DOCUMENT" in original.match_summary["rules_triggered"]
    detail = client.get(f"{API}/invoices/{invoice_id}", headers=admin["headers"]).json()
    alerts = alerts_by_rule(detail, "INV_DUPLICATE_DOCUMENT")
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "critical"
    assert alerts[0]["observed_value"].startswith("SHA-256 ")
    assert "INV-2026-0042-COPY" in alerts[0]["difference"]
    assert {item["type"] for item in alerts[0]["evidence"]} >= {"document", "invoice"}
