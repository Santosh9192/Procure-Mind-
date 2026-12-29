"""Integration tests for invoice upload, extraction, listing, detail and audit events."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.utils.hashing import sha256_bytes
from app.utils.synthetic import SyntheticInvoice, make_jpg, make_png, make_scanned_pdf, make_text_pdf
from tests.conftest import API, DEFAULT_DOC_TYPES
from tests.helpers import alert_rule_ids, upload_and_fetch


def test_upload_digital_pdf_creates_invoice_with_extracted_fields(
    client: TestClient, register_org, upload_invoice, create_vendor
) -> None:
    admin = register_org()
    vendor = create_vendor(admin)

    data = make_text_pdf(SyntheticInvoice())
    document, invoice = upload_and_fetch(client, admin, upload_invoice, data, "invoice.pdf")

    assert document["status"] == "processed", document
    assert document["processing_error"] is None
    assert document["mime_type"] == "application/pdf"
    assert document["page_count"] == 1
    assert document["checksum_sha256"] == sha256_bytes(data)
    assert document["uploaded_by_user_id"] == admin["user"]["id"]
    assert invoice is not None
    assert invoice["invoice_number"] == "INV-2026-0042"
    assert invoice["invoice_date"] == "2026-03-12"
    assert invoice["due_date"] == "2026-04-11"
    assert invoice["currency"] == "USD"
    assert invoice["subtotal"] == "500.00"
    assert invoice["tax_amount"] == "50.00"
    assert invoice["total_amount"] == "550.00"
    assert invoice["vendor_id"] == vendor["id"]
    assert invoice["po_number_raw"] == "PO-2026-1001"
    assert invoice["extraction_method"] == "pdf_text"
    assert invoice["extraction_confidence"] == "100.00"
    assert invoice["status"] == "exception"  # PO-2026-1001 does not exist yet
    assert invoice["match_status"] == "unmatched"
    assert invoice["document"]["id"] == document["id"]
    assert [item["description"] for item in invoice["items"]] == ["Industrial Bearings", "Steel Fasteners Kit"]
    assert invoice["items"][0]["line_total"] == "250.00"
    assert invoice["items"][0]["purchase_order_item_id"] is None

    # Raw extraction and normalized data are both stored.
    assert invoice["raw_extraction"]["fields"]["invoice_number"] == "INV-2026-0042"
    assert invoice["raw_extraction"]["text_method"] == "pdf_text"
    assert "Vendor: Acme" in invoice["raw_extraction"]["raw_text"]
    assert any(alert["rule_id"] == "INV_MISSING_PO" for alert in invoice["alerts"])

    fetched_document = client.get(f"{API}/documents/{document['id']}", headers=admin["headers"])
    assert fetched_document.json()["invoice_id"] == invoice["id"]


def test_upload_scanned_pdf_uses_ocr(
    client: TestClient, register_org, upload_invoice, create_vendor
) -> None:
    admin = register_org()
    create_vendor(admin)
    document, invoice = upload_and_fetch(client, admin, upload_invoice, make_scanned_pdf(SyntheticInvoice()), "scan.pdf")
    assert document["status"] == "processed", document
    assert invoice is not None
    assert invoice["extraction_method"] == "ocr"
    assert invoice["invoice_number"] == "INV-2026-0042"
    assert invoice["total_amount"] == "550.00"
    assert invoice["raw_extraction"]["text_extraction"]["ocr_pages"] == [0]
    assert len(invoice["items"]) == 2


def test_upload_png_and_jpg_scans(client: TestClient, register_org, upload_invoice, create_vendor) -> None:
    admin = register_org()
    create_vendor(admin)

    document_png, invoice_png = upload_and_fetch(client, admin, upload_invoice, make_png(SyntheticInvoice()), "scan.png", "image/png")
    assert document_png["status"] == "processed", document_png
    assert document_png["mime_type"] == "image/png"
    assert invoice_png is not None and invoice_png["extraction_method"] == "ocr"
    assert invoice_png["total_amount"] == "550.00"

    jpg_invoice = SyntheticInvoice(invoice_number="INV-2026-0043", invoice_date="2026-03-14", due_date="2026-04-13")
    document_jpg, invoice_jpg = upload_and_fetch(client, admin, upload_invoice, make_jpg(jpg_invoice), "scan.jpg", "image/jpeg")
    assert document_jpg["status"] == "processed", document_jpg
    assert invoice_jpg is not None and invoice_jpg["invoice_number"] == "INV-2026-0043"
    assert invoice_jpg["items"][0]["quantity"] == "10.000"


def test_vendor_is_auto_created_when_missing_and_reused_later(
    client: TestClient, register_org, upload_invoice
) -> None:
    admin = register_org()
    _, invoice = upload_and_fetch(client, admin, upload_invoice, make_text_pdf(SyntheticInvoice()), "first.pdf")
    assert invoice is not None
    vendor_id = invoice["vendor_id"]
    vendor = client.get(f"{API}/vendors/{vendor_id}", headers=admin["headers"]).json()
    assert vendor["name"] == "Acme Industrial Supplies Inc"  # trailing period is stripped on extraction
    assert vendor["tax_id"] == "US-94-1234567"
    assert vendor["status"] == "pending_review"
    assert vendor["code"].startswith("V-")

    second = SyntheticInvoice(invoice_number="INV-2026-0099", invoice_date="2026-03-20", due_date="2026-04-19")
    _, second_invoice = upload_and_fetch(client, admin, upload_invoice, make_text_pdf(second), "second.pdf")
    assert second_invoice is not None
    assert second_invoice["vendor_id"] == vendor_id
    vendors = client.get(f"{API}/vendors", headers=admin["headers"]).json()
    assert vendors["total"] == 1


def test_duplicate_file_hash_is_rejected(
    client: TestClient, register_org, upload_invoice, create_vendor
) -> None:
    admin = register_org()
    create_vendor(admin)
    data = make_text_pdf(SyntheticInvoice())
    document, invoice = upload_and_fetch(client, admin, upload_invoice, data, "invoice.pdf")
    assert invoice is not None

    status_code, body = upload_invoice(admin, data, "invoice-copy.pdf")
    assert status_code == 409
    assert body["error"]["code"] == "duplicate_document"
    assert body["error"]["details"]["existing_document_id"] == document["id"]
    assert body["error"]["details"]["existing_invoice_id"] == invoice["id"]
    assert body["error"]["details"]["checksum_sha256"] == sha256_bytes(data)

    # Only one document exists after the rejected upload.
    documents = client.get(f"{API}/documents", headers=admin["headers"]).json()
    assert documents["total"] == 1


def test_invalid_documents_are_rejected_safely(
    client: TestClient, register_org, upload_invoice
) -> None:
    admin = register_org()
    valid_pdf = make_text_pdf(SyntheticInvoice())
    valid_png = make_png(SyntheticInvoice())

    cases = [
        ("notes.txt", b"plain text invoice", "text/plain", 415, "unsupported_file_type"),
        ("fake.pdf", b"not a pdf at all", "application/pdf", 400, "invalid_file_content"),
        ("picture.png", valid_pdf, "image/png", 400, "file_type_mismatch"),
        ("invoice.pdf", valid_pdf, "image/png", 400, "mime_type_mismatch"),
        ("invoice.pdf", b"", "application/pdf", 400, "empty_file"),
        ("broken.pdf", valid_pdf[:300], "application/pdf", 400, None),
        ("broken.png", valid_png[:80] + b"\x00" * 200, "image/png", 400, None),
    ]
    for filename, data, content_type, expected_status, expected_code in cases:
        status_code, body = upload_invoice(admin, data, filename, content_type)
        assert status_code == expected_status, (filename, body)
        if expected_code is not None:
            assert body["error"]["code"] == expected_code, (filename, body)

    assert client.get(f"{API}/documents", headers=admin["headers"]).json()["total"] == 0
    assert client.get(f"{API}/invoices", headers=admin["headers"]).json()["total"] == 0


def test_oversized_upload_is_rejected(client: TestClient, register_org, upload_invoice) -> None:
    from app.core.config import get_settings

    admin = register_org()
    settings = get_settings()
    original_limit = settings.max_upload_size_mb
    settings.max_upload_size_mb = 1
    try:
        big_pdf = make_text_pdf(SyntheticInvoice()) + b"\n" * (1024 * 1024)
        status_code, body = upload_invoice(admin, big_pdf, "big.pdf", "application/pdf")
    finally:
        settings.max_upload_size_mb = original_limit
    assert status_code == 413
    assert body["error"]["code"] == "file_too_large"


def test_document_without_invoice_number_fails_processing(client: TestClient, register_org, upload_invoice) -> None:
    admin = register_org()
    empty_pdf_doc = __import__("pymupdf").open()
    empty_pdf_doc.new_page().insert_text((72, 72), "Scanned image without invoice data")
    data = empty_pdf_doc.tobytes()
    empty_pdf_doc.close()

    document, invoice = upload_and_fetch(client, admin, upload_invoice, data, "blank.pdf")
    assert document["status"] == "failed"
    assert invoice is None
    assert document["invoice_id"] is None
    assert "could not be extracted" in document["processing_error"]
    assert client.get(f"{API}/invoices", headers=admin["headers"]).json()["total"] == 0

    failed_docs = client.get(f"{API}/documents", params={"status": "failed"}, headers=admin["headers"]).json()
    assert failed_docs["total"] == 1


def test_invoice_listing_search_filter_and_pagination(
    client: TestClient, register_org, upload_invoice, create_vendor
) -> None:
    admin = register_org()
    vendor = create_vendor(admin)

    upload_and_fetch(client, admin, upload_invoice, make_text_pdf(SyntheticInvoice()), "one.pdf")
    second = SyntheticInvoice(invoice_number="INV-2026-0050", vendor_name="Acme Industrial Supplies Inc.", invoice_date="2026-02-01", due_date="2026-03-01", currency="EUR", items=[("Industrial Bearings", "10", "30.00", "300.00"), ("Steel Fasteners Kit", "20", "10.00", "200.00")], subtotal="500.00", tax="0.00", total="500.00", tax_label="Tax (0%)")
    upload_and_fetch(client, admin, upload_invoice, make_text_pdf(second), "two.pdf")
    third = SyntheticInvoice(invoice_number="ZZ-2026-0001", vendor_name="Zeta Trading LLC", vendor_tax_id="US-11-2222222", po_number="", invoice_date="2026-01-15", due_date="2026-02-14", currency="GBP", total="120.00", subtotal="100.00", tax="20.00")
    upload_and_fetch(client, admin, upload_invoice, make_text_pdf(third), "three.pdf")

    all_invoices = client.get(f"{API}/invoices", headers=admin["headers"]).json()
    assert all_invoices["total"] == 3
    assert [item["invoice_number"] for item in all_invoices["items"]] == ["INV-2026-0042", "INV-2026-0050", "ZZ-2026-0001"]

    page_one = client.get(f"{API}/invoices", params={"limit": 2, "offset": 0}, headers=admin["headers"]).json()
    page_two = client.get(f"{API}/invoices", params={"limit": 2, "offset": 2}, headers=admin["headers"]).json()
    assert len(page_one["items"]) == 2 and len(page_two["items"]) == 1
    assert page_one["total"] == 3

    assert client.get(f"{API}/invoices", params={"search": "0050"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/invoices", params={"search": "zeta"}, headers=admin["headers"]).json()["total"] == 1
    by_vendor = client.get(f"{API}/invoices", params={"vendor_id": vendor["id"]}, headers=admin["headers"]).json()
    assert by_vendor["total"] == 2
    assert client.get(f"{API}/invoices", params={"currency": "GBP"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/invoices", params={"status": "matched"}, headers=admin["headers"]).json()["total"] == 0
    assert client.get(f"{API}/invoices", params={"min_total": "520"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/invoices", params={"max_total": "130"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/invoices", params={"date_from": "2026-02-01", "date_to": "2026-03-01"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/invoices", params={"limit": 0}, headers=admin["headers"]).status_code == 422


def test_invoice_detail_is_organization_scoped(
    client: TestClient, register_org, upload_invoice, create_vendor
) -> None:
    admin_a = register_org(organization_name="Alpha LLC")
    admin_b = register_org(organization_name="Beta LLC")
    create_vendor(admin_a)
    _, invoice = upload_and_fetch(client, admin_a, upload_invoice, make_text_pdf(SyntheticInvoice()), "a.pdf")
    assert invoice is not None

    assert client.get(f"{API}/invoices", headers=admin_b["headers"]).json()["total"] == 0
    assert client.get(f"{API}/invoices/{invoice['id']}", headers=admin_b["headers"]).status_code == 404
    for alert in invoice["alerts"]:
        assert client.get(f"{API}/risk/alerts/{alert['id']}", headers=admin_b["headers"]).status_code == 404
    assert client.get(f"{API}/documents/{invoice['document']['id']}", headers=admin_b["headers"]).status_code == 404
    assert client.post(f"{API}/invoices/{invoice['id']}/evaluate", headers=admin_b["headers"]).status_code == 404


def test_invoice_permissions(client: TestClient, register_org, add_user, upload_invoice) -> None:
    admin = register_org()
    manager = add_user(admin=admin, role="procurement_manager")
    auditor = add_user(admin=admin, role="auditor")

    # Unauthenticated requests are rejected.
    response = client.post(f"{API}/invoices/upload", files={"file": ("invoice.pdf", make_text_pdf(SyntheticInvoice()), "application/pdf")})
    assert response.status_code == 401

    # Auditor cannot upload or evaluate.
    status_code, body = upload_invoice(auditor, make_text_pdf(SyntheticInvoice()), "audit.pdf")
    assert status_code == 403
    assert body["error"]["code"] == "permission_denied"

    # Manager can upload.
    document, invoice = upload_and_fetch(client, manager, upload_invoice, make_text_pdf(SyntheticInvoice()), "manager.pdf")
    assert document["status"] == "processed"
    assert invoice is not None

    # Auditor can read invoices and documents.
    assert client.get(f"{API}/invoices", headers=auditor["headers"]).json()["total"] == 1
    assert client.get(f"{API}/documents/{document['id']}", headers=auditor["headers"]).status_code == 200
    assert client.post(f"{API}/invoices/{invoice['id']}/evaluate", headers=auditor["headers"]).status_code == 403


def test_audit_events_are_recorded_for_upload_and_processing(
    client: TestClient, register_org, upload_invoice, create_vendor
) -> None:
    admin = register_org()
    create_vendor(admin)
    _, invoice = upload_and_fetch(client, admin, upload_invoice, make_text_pdf(SyntheticInvoice()), "audit.pdf")
    assert invoice is not None

    logs = client.get(f"{API}/audit-logs", params={"limit": 100}, headers=admin["headers"]).json()
    actions = [item["action"] for item in logs["items"]]
    for expected in ("document.uploaded", "invoice.processed", "invoice.evaluated", "vendor.created", "auth.register"):
        assert expected in actions, actions

    processed = next(item for item in logs["items"] if item["action"] == "invoice.processed")
    assert processed["entity_id"] == invoice["id"]
    assert processed["metadata"]["extraction_method"] == "pdf_text"
    assert processed["organization_id"] == admin["organization"]["id"]

    evaluated = next(item for item in logs["items"] if item["action"] == "invoice.evaluated")
    assert evaluated["metadata"]["match_status"] == "unmatched"
    assert "INV_MISSING_PO" in evaluated["metadata"]["rules_triggered"]
