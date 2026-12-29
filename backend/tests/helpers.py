"""Helpers for invoice tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import API


def upload_and_fetch(
    client: TestClient,
    actor: dict,
    upload,
    data: bytes,
    filename: str = "invoice.pdf",
    content_type: str | None = None,
) -> tuple[dict, dict | None]:
    """Upload a document, verify processing finished, and return (document, invoice detail)."""
    status_code, body = upload(actor, data, filename, content_type)
    assert status_code == 202, body
    document_id = body["document"]["id"]
    document_response = client.get(f"{API}/documents/{document_id}", headers=actor["headers"])
    assert document_response.status_code == 200, document_response.text
    document = document_response.json()
    assert document["status"] in ("processed", "failed"), document
    invoice = None
    if document["invoice_id"]:
        invoice_response = client.get(f"{API}/invoices/{document['invoice_id']}", headers=actor["headers"])
        assert invoice_response.status_code == 200, invoice_response.text
        invoice = invoice_response.json()
    return document, invoice


def alert_rule_ids(invoice: dict) -> set[str]:
    return {alert["rule_id"] for alert in invoice["alerts"]}


def alerts_by_rule(invoice: dict, rule_id: str) -> list[dict]:
    return [alert for alert in invoice["alerts"] if alert["rule_id"] == rule_id]
