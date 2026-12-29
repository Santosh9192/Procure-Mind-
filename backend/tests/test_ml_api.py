"""API tests for ML inference, model information and vendor risk analysis."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.utils.synthetic import SyntheticInvoice, make_text_pdf
from tests.conftest import API
from tests.helpers import upload_and_fetch


def _upload(client: TestClient, actor: dict, upload_invoice, **overrides) -> dict:
    document, invoice = upload_and_fetch(
        client, actor, upload_invoice, make_text_pdf(SyntheticInvoice(**overrides)), "invoice.pdf"
    )
    assert document["status"] == "processed", document
    assert invoice is not None
    return invoice


def _transaction_payload(**overrides) -> dict:
    payload = {
        "vendor_id": "V-API-1",
        "transaction_id": "T-API-1",
        "invoice_date": "2026-03-12",
        "amount": "24000.00",
        "po_amount": "1200.00",
        "invoice_quantity": "10",
        "po_quantity": "10",
        "unit_price": "2400.00",
        "po_unit_price": "120.00",
        "vendor_mean_amount": "1000.00",
        "vendor_median_amount": "980.00",
        "vendor_std_amount": "120.00",
        "vendor_max_amount": "1300.00",
        "previous_invoice_amount": "1010.00",
        "vendor_prior_invoice_count": 25,
        "vendor_transaction_count_30d": 8,
        "vendor_amount_30d": "8100.00",
        "vendor_amount_7d": "3400.00",
        "days_since_previous_invoice": 2,
        "same_day_invoice_count": 1,
        "identical_amount_count_30d": 3,
        "payment_count_7d": 5,
        "payment_count_30d": 8,
        "vendor_tenure_days": 400,
        "duplicate_number_flag": True,
        "vendor_profile_change_flag": True,
        "vendor_profile_change_days_ago": 4,
    }
    payload.update(overrides)
    return payload


def test_model_listing_and_info(client: TestClient, register_org, add_user, trained_model) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")

    listed = client.get(f"{API}/ml/models", headers=auditor["headers"])
    assert listed.status_code == 200
    body = listed.json()
    assert body["active_version"] == "v1"
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["name"] == "procurement_risk"
    assert item["version"] == "v1"
    assert item["algorithm"] == "RandomForestClassifier"
    assert item["is_active"] is True
    assert item["training_rows"] > 0
    assert item["feature_count"] == 27
    assert item["metrics"] is None
    assert "synthetic" in body["disclaimer"].lower()

    info = client.get(f"{API}/ml/models/v1", headers=admin["headers"])
    assert info.status_code == 200
    assert info.json()["metrics"]["classifier"]["test"]["f1"] >= 0

    missing = client.get(f"{API}/ml/models/v99", headers=admin["headers"])
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "model_not_found"

    unauthenticated = client.get(f"{API}/ml/models")
    assert unauthenticated.status_code == 401


def test_evaluation_endpoints(client: TestClient, register_org, add_user, trained_model) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")

    active = client.get(f"{API}/ml/evaluation", headers=auditor["headers"])
    assert active.status_code == 200, active.text
    body = active.json()
    assert body["version"] == "v1"
    metrics = body["metrics"]
    for split in ("train", "validation", "test"):
        assert "precision" in metrics["classifier"][split]
        assert "f1" in metrics["classifier"][split]
        assert "false_positive_rate" in metrics["classifier"][split]
        assert "confusion_matrix" in metrics["anomaly"][split]
    assert metrics["dataset"]["dataset_fingerprint"]
    assert body["feature_importance"]
    assert "synthetic" in body["disclaimer"].lower()

    by_version = client.get(f"{API}/ml/evaluation/v1", headers=admin["headers"])
    assert by_version.status_code == 200
    assert by_version.json()["metrics"]["classifier"]["test"]["pr_auc"] >= 0
    assert client.get(f"{API}/ml/evaluation/v99", headers=admin["headers"]).status_code == 404


def test_model_absent_returns_clear_errors(client: TestClient, register_org) -> None:
    admin = register_org()
    listed = client.get(f"{API}/ml/models", headers=admin["headers"]).json()
    assert listed["items"] == [] and listed["active_version"] is None
    missing = client.get(f"{API}/ml/evaluation", headers=admin["headers"])
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "model_not_found"
    infer = client.post(f"{API}/ml/infer/transaction", json=_transaction_payload(), headers=admin["headers"])
    assert infer.status_code == 404
    assert infer.json()["error"]["code"] == "model_not_found"


def test_transaction_inference(client: TestClient, register_org, add_user, trained_model) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")

    suspicious = client.post(f"{API}/ml/infer/transaction", json=_transaction_payload(), headers=auditor["headers"])
    assert suspicious.status_code == 200, suspicious.text
    result = suspicious.json()
    assert result["transaction_id"] == "T-API-1"
    assert result["vendor_id"] == "V-API-1"
    assert result["model"]["version"] == "v1"
    assert result["model"]["algorithm"] == "RandomForestClassifier"
    assert 0 <= result["fraud"]["probability"] <= 1
    assert 0 <= result["anomaly"]["score"] <= 100
    assert 0 < result["fraud"]["threshold"] < 1
    assert isinstance(result["fraud"]["is_fraud"], bool)
    assert isinstance(result["anomaly"]["is_anomaly"], bool)
    assert "not a fraud probability" in result["anomaly"]["meaning"].lower()
    assert result["risk_level"] in {"low", "medium", "high", "critical"}
    assert len(result["top_factors"]) == 5
    assert "synthetic" in result["disclaimer"].lower()

    low_history = _transaction_payload(
        amount="1000.00",
        po_amount="1000.00",
        invoice_quantity="10",
        po_quantity="10",
        unit_price="100.00",
        po_unit_price="100.00",
        vendor_mean_amount="990.00",
        vendor_median_amount="1000.00",
        vendor_std_amount="60.00",
        vendor_max_amount="1100.00",
        previous_invoice_amount="1020.00",
        identical_amount_count_30d=0,
        payment_count_7d=1,
        payment_count_30d=2,
        same_day_invoice_count=0,
        duplicate_number_flag=False,
        vendor_profile_change_flag=False,
        vendor_profile_change_days_ago=None,
    )
    normal = client.post(f"{API}/ml/infer/transaction", json=low_history, headers=admin["headers"])
    assert normal.status_code == 200, normal.text
    assert normal.json()["fraud"]["probability"] <= suspicious.json()["fraud"]["probability"]

    invalid = client.post(f"{API}/ml/infer/transaction", json={"vendor_id": "V1", "amount": "-1"}, headers=admin["headers"])
    assert invalid.status_code == 422
    missing_amount = client.post(f"{API}/ml/infer/transaction", json={"vendor_id": "V1"}, headers=admin["headers"])
    assert missing_amount.status_code == 422
    assert client.post(f"{API}/ml/infer/transaction", json=_transaction_payload()).status_code == 401


def test_invoice_inference_uses_stored_data(
    client: TestClient, register_org, add_user, trained_model, upload_invoice, create_vendor, create_po
) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(client, admin, upload_invoice)

    response = client.post(f"{API}/ml/infer/invoice/{invoice['id']}", headers=auditor["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["invoice_id"] == invoice["id"]
    assert body["vendor_id"] == invoice["vendor_id"]
    assert body["model"]["version"] == "v1"
    assert body["fraud"]["probability"] >= 0
    assert body["anomaly"]["score"] >= 0
    assert body["risk_level"] in {"low", "medium", "high", "critical"}
    assert len(body["top_factors"]) == 5

    # Second invoice from the same vendor: history is used, and the result stays valid.
    second = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0700", invoice_date="2026-05-01", due_date="2026-05-31")
    second_result = client.post(f"{API}/ml/infer/invoice/{second['id']}", headers=admin["headers"])
    assert second_result.status_code == 200, second_result.text
    assert second_result.json()["vendor_id"] == invoice["vendor_id"]

    # Organization isolation and missing invoice.
    other_admin = register_org(organization_name="Other Org")
    assert client.post(f"{API}/ml/infer/invoice/{invoice['id']}", headers=other_admin["headers"]).status_code == 404
    assert client.post(f"{API}/ml/infer/invoice/{uuid.uuid4()}", headers=admin["headers"]).status_code == 404


def test_vendor_risk_analysis(
    client: TestClient, register_org, add_user, trained_model, upload_invoice, create_vendor, create_po
) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")
    vendor = create_vendor(admin)
    empty_vendor = create_vendor(admin, name="Zeta Trading LLC", code="V-EMPTY", tax_id="US-11-2222222")
    create_po(admin, vendor["id"])
    _upload(client, admin, upload_invoice)
    _upload(client, admin, upload_invoice, invoice_number="INV-2026-0800", invoice_date="2026-06-01", due_date="2026-06-30")

    risk = client.get(f"{API}/ml/vendors/{vendor['id']}/risk", headers=auditor["headers"])
    assert risk.status_code == 200, risk.text
    body = risk.json()
    assert body["vendor_id"] == vendor["id"]
    assert body["invoice_count"] == 2
    assert body["insufficient_data"] is False
    assert len(body["recent_invoices"]) == 2
    assert body["mean_fraud_probability"] is not None
    assert body["max_anomaly_score"] is not None
    assert body["risk_level"] in {"low", "medium", "high", "critical"}
    assert body["model"]["version"] == "v1"
    assert isinstance(body["duplicate_alert_count"], int)
    assert body["total_amount"] == "1100.00"
    assert len(body["top_drivers"]) <= 5

    empty = client.get(f"{API}/ml/vendors/{empty_vendor['id']}/risk", headers=admin["headers"])
    assert empty.status_code == 200
    assert empty.json()["insufficient_data"] is True
    assert empty.json()["recent_invoices"] == []

    other_admin = register_org(organization_name="Other Org")
    assert client.get(f"{API}/ml/vendors/{vendor['id']}/risk", headers=other_admin["headers"]).status_code == 404
    assert client.get(f"{API}/ml/vendors/{uuid.uuid4()}/risk", headers=admin["headers"]).status_code == 404
