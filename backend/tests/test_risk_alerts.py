"""Integration tests for risk rule configuration and the alert API."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.services import risk_rules
from app.utils.synthetic import SyntheticInvoice, make_text_pdf
from tests.conftest import API
from tests.helpers import alert_rule_ids, alerts_by_rule, upload_and_fetch

PRICE_VARIANCE_OVERRIDES = dict(
    # Industrial Bearings: 28.00 vs PO 25.00 = 12% variance.
    items=[("Industrial Bearings", "10", "28.00", "280.00"), ("Steel Fasteners Kit", "20", "12.50", "250.00")],
    subtotal="530.00",
    tax="53.00",
    total="583.00",
)


def _upload(client: TestClient, actor: dict, upload_invoice, **overrides) -> dict:
    document, invoice = upload_and_fetch(client, actor, upload_invoice, make_text_pdf(SyntheticInvoice(**overrides)), "invoice.pdf")
    assert document["status"] == "processed", document
    assert invoice is not None
    return invoice


def test_rule_registry_lists_all_rules_with_defaults(client: TestClient, register_org) -> None:
    admin = register_org()
    response = client.get(f"{API}/risk/rules", headers=admin["headers"])
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 16
    by_id = {item["rule_id"]: item for item in items}
    assert set(by_id) == set(risk_rules.RULES)
    price = by_id["PO_UNIT_PRICE_VARIANCE"]
    assert price["category"] == "matching"
    assert price["enabled"] is True
    assert price["severity"] == "medium"
    assert price["parameters"] == {"price_tolerance_pct": "2", "amount_tolerance": "0.01"}
    assert price["default_parameters"] == {"price_tolerance_pct": "2", "amount_tolerance": "0.01"}
    assert price["configured"] is False
    assert by_id["INV_DUPLICATE_DOCUMENT"]["severity"] == "critical"


def test_rule_configuration_changes_matching_behaviour(
    client: TestClient, register_org, create_vendor, create_po, upload_invoice
) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])

    # Default: 12% price difference raises PO_UNIT_PRICE_VARIANCE.
    first = _upload(client, admin, upload_invoice, **PRICE_VARIANCE_OVERRIDES)
    assert len(alerts_by_rule(first, "PO_UNIT_PRICE_VARIANCE")) == 1

    # Raise the tolerance to 15%: the same variance is now accepted.
    updated = client.patch(
        f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE",
        json={"parameters": {"price_tolerance_pct": "15"}},
        headers=admin["headers"],
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["configured"] is True
    assert body["parameters"]["price_tolerance_pct"] == "15"
    assert body["parameters"]["amount_tolerance"] == "0.01"  # default kept

    second = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0501", **PRICE_VARIANCE_OVERRIDES)
    assert "PO_UNIT_PRICE_VARIANCE" not in alert_rule_ids(second)

    # Re-evaluate the first invoice: the open alert disappears under the new tolerance.
    re_evaluated = client.post(f"{API}/invoices/{first['id']}/evaluate", headers=admin["headers"]).json()
    assert "PO_UNIT_PRICE_VARIANCE" not in alert_rule_ids(re_evaluated)

    # Disable the rule and use the smallest tolerance: still no alert.
    client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"parameters": {"price_tolerance_pct": "1"}}, headers=admin["headers"])
    disabled = client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"enabled": False}, headers=admin["headers"])
    assert disabled.json()["enabled"] is False
    third = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0502", **PRICE_VARIANCE_OVERRIDES)
    assert "PO_UNIT_PRICE_VARIANCE" not in alert_rule_ids(third)

    # Reset parameters: defaults return.
    reset = client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"parameters": None}, headers=admin["headers"])
    assert reset.status_code == 200
    assert reset.json()["parameters"] == {"price_tolerance_pct": "2", "amount_tolerance": "0.01"}

    # Severity override and reset.
    high = client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"severity": "high", "enabled": True}, headers=admin["headers"])
    assert high.json()["severity"] == "high"
    fourth = _upload(client, admin, upload_invoice, invoice_number="INV-2026-0503", **PRICE_VARIANCE_OVERRIDES)
    alert = alerts_by_rule(fourth, "PO_UNIT_PRICE_VARIANCE")[0]
    assert alert["severity"] == "high" and alert["score"] == "75.00"
    cleared = client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"severity": None}, headers=admin["headers"])
    assert cleared.json()["severity"] == "medium"

    logs = client.get(f"{API}/audit-logs", params={"action": "risk_rule.updated"}, headers=admin["headers"]).json()
    assert logs["total"] >= 5
    assert logs["items"][0]["metadata"]["rule_id"] == "PO_UNIT_PRICE_VARIANCE"


def test_rule_configuration_validation_and_permissions(
    client: TestClient, register_org, add_user
) -> None:
    admin = register_org()
    manager = add_user(admin=admin, role="procurement_manager")
    auditor = add_user(admin=admin, role="auditor")

    # Unknown rule.
    unknown = client.patch(f"{API}/risk/rules/NOT_A_RULE", json={"enabled": False}, headers=admin["headers"])
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "rule_not_found"

    # Invalid parameter values and unknown parameters.
    too_high = client.patch(
        f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE",
        json={"parameters": {"price_tolerance_pct": "150"}},
        headers=admin["headers"],
    )
    assert too_high.status_code == 422
    assert too_high.json()["error"]["code"] == "invalid_rule_parameter"
    wrong_type = client.patch(
        f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE",
        json={"parameters": {"price_tolerance_pct": "high"}},
        headers=admin["headers"],
    )
    assert wrong_type.status_code == 422
    negative_int = client.patch(
        f"{API}/risk/rules/VENDOR_PROFILE_RECENTLY_CHANGED",
        json={"parameters": {"window_days": -1}},
        headers=admin["headers"],
    )
    assert negative_int.status_code == 422
    unknown_param = client.patch(
        f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE",
        json={"parameters": {"does_not_exist": "1"}},
        headers=admin["headers"],
    )
    assert unknown_param.status_code == 422
    assert unknown_param.json()["error"]["code"] == "unknown_rule_parameter"
    empty = client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={}, headers=admin["headers"])
    assert empty.status_code == 422
    null_enabled = client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"enabled": None}, headers=admin["headers"])
    assert null_enabled.status_code == 422

    # Auditor can read but cannot change rules; manager can.
    assert client.get(f"{API}/risk/rules", headers=auditor["headers"]).status_code == 200
    assert client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"enabled": False}, headers=auditor["headers"]).status_code == 403
    assert client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"enabled": False}, headers=manager["headers"]).status_code == 200


def test_rules_are_configured_per_organization(client: TestClient, register_org) -> None:
    admin_a = register_org(organization_name="Alpha LLC")
    admin_b = register_org(organization_name="Beta LLC")
    client.patch(f"{API}/risk/rules/PO_UNIT_PRICE_VARIANCE", json={"enabled": False}, headers=admin_a["headers"])
    rules_a = {r["rule_id"]: r for r in client.get(f"{API}/risk/rules", headers=admin_a["headers"]).json()["items"]}
    rules_b = {r["rule_id"]: r for r in client.get(f"{API}/risk/rules", headers=admin_b["headers"]).json()["items"]}
    assert rules_a["PO_UNIT_PRICE_VARIANCE"]["enabled"] is False
    assert rules_b["PO_UNIT_PRICE_VARIANCE"]["enabled"] is True


def test_alert_api_listing_detail_fields_and_lifecycle(
    client: TestClient, register_org, add_user, create_vendor, create_po, upload_invoice
) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")
    manager = add_user(admin=admin, role="procurement_manager")
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(client, admin, upload_invoice, **PRICE_VARIANCE_OVERRIDES)
    assert alert_rule_ids(invoice) == {"PO_UNIT_PRICE_VARIANCE", "PO_AMOUNT_EXCEEDED"}

    listed = client.get(f"{API}/risk/alerts", params={"invoice_id": invoice["id"]}, headers=auditor["headers"])
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["total"] == 2
    for alert in payload["items"]:
        # Every alert contains the required structured fields.
        for field in ("rule_id", "category", "observed_value", "expected_value", "difference", "severity", "explanation", "evidence", "created_at"):
            assert alert[field] not in (None, ""), (field, alert)
        assert isinstance(alert["evidence"], list) and alert["evidence"]
        assert alert["organization_id"] == admin["organization"]["id"]
        assert alert["invoice_id"] == invoice["id"]

    by_rule = client.get(f"{API}/risk/alerts", params={"rule_id": "PO_UNIT_PRICE_VARIANCE", "severity": "medium"}, headers=admin["headers"]).json()
    assert by_rule["total"] == 1
    assert client.get(f"{API}/risk/alerts", params={"category": "matching"}, headers=admin["headers"]).json()["total"] == 2
    assert client.get(f"{API}/risk/alerts", params={"status": "open"}, headers=admin["headers"]).json()["total"] == 2
    assert client.get(f"{API}/risk/alerts", params={"search": "unit price"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/risk/alerts", params={"vendor_id": vendor["id"]}, headers=admin["headers"]).json()["total"] == 2

    alert_id = by_rule["items"][0]["id"]
    detail = client.get(f"{API}/risk/alerts/{alert_id}", headers=auditor["headers"]).json()
    assert detail["status"] == "open"
    assert detail["resolved_by_user_id"] is None and detail["resolved_at"] is None

    # Auditor cannot change status; manager can.
    assert client.patch(f"{API}/risk/alerts/{alert_id}", json={"status": "acknowledged"}, headers=auditor["headers"]).status_code == 403
    acked = client.patch(f"{API}/risk/alerts/{alert_id}", json={"status": "acknowledged"}, headers=manager["headers"])
    assert acked.status_code == 200
    assert acked.json()["status"] == "acknowledged"
    same = client.patch(f"{API}/risk/alerts/{alert_id}", json={"status": "acknowledged"}, headers=manager["headers"])
    assert same.status_code == 200
    investigating = client.patch(
        f"{API}/risk/alerts/{alert_id}",
        json={"status": "investigating", "note": "Checking with the buyer."},
        headers=manager["headers"],
    )
    assert investigating.status_code == 200
    resolved = client.patch(
        f"{API}/risk/alerts/{alert_id}",
        json={"status": "resolved", "note": "Approved price change."},
        headers=admin["headers"],
    )
    assert resolved.status_code == 200
    resolved_body = resolved.json()
    assert resolved_body["status"] == "resolved"
    assert resolved_body["resolved_by_user_id"] == admin["user"]["id"]
    assert resolved_body["resolved_at"] is not None

    # Terminal states cannot change again; skipping states is not allowed.
    invalid = client.patch(f"{API}/risk/alerts/{alert_id}", json={"status": "open"}, headers=admin["headers"])
    assert invalid.status_code == 409
    assert invalid.json()["error"]["code"] == "invalid_alert_transition"
    other_alert = next(a for a in listed.json()["items"] if a["id"] != alert_id)
    skip = client.patch(f"{API}/risk/alerts/{other_alert['id']}", json={"status": "resolved"}, headers=admin["headers"])
    assert skip.status_code == 200  # open -> resolved is allowed
    dismissed = client.patch(
        f"{API}/risk/alerts/{other_alert['id']}",
        json={"status": "dismissed"},
        headers=admin["headers"],
    )
    assert dismissed.status_code == 409  # resolved is terminal

    logs = client.get(f"{API}/audit-logs", params={"action": "risk_alert.status_changed"}, headers=admin["headers"]).json()
    assert logs["total"] == 4
    notes = [item["metadata"].get("note") for item in logs["items"]]
    assert "Checking with the buyer." in notes


def test_re_evaluation_is_idempotent_and_preserves_human_decisions(
    client: TestClient, register_org, create_vendor, create_po, upload_invoice
) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    create_po(admin, vendor["id"])
    invoice = _upload(client, admin, upload_invoice, **PRICE_VARIANCE_OVERRIDES)
    original_alerts = invoice["alerts"]
    assert len(original_alerts) == 2
    price_alert_id = alerts_by_rule(invoice, "PO_UNIT_PRICE_VARIANCE")[0]["id"]

    # Dismiss one alert, then re-evaluate twice.
    dismissed = client.patch(f"{API}/risk/alerts/{price_alert_id}", json={"status": "dismissed"}, headers=admin["headers"])
    assert dismissed.status_code == 200
    first = client.post(f"{API}/invoices/{invoice['id']}/evaluate", headers=admin["headers"])
    assert first.status_code == 200
    second = client.post(f"{API}/invoices/{invoice['id']}/evaluate", headers=admin["headers"]).json()

    assert len(second["alerts"]) == 2
    assert {alert["id"] for alert in second["alerts"]} == {alert["id"] for alert in original_alerts}
    kept = alerts_by_rule(second, "PO_UNIT_PRICE_VARIANCE")[0]
    assert kept["status"] == "dismissed"
    assert kept["resolved_by_user_id"] == admin["user"]["id"]
    assert alerts_by_rule(second, "PO_AMOUNT_EXCEEDED")[0]["status"] == "open"

    logs = client.get(f"{API}/audit-logs", params={"action": "invoice.evaluated"}, headers=admin["headers"]).json()
    assert logs["total"] == 3


def test_alert_isolation(client: TestClient, register_org, create_vendor, create_po, upload_invoice) -> None:
    admin_a = register_org(organization_name="Alpha LLC")
    admin_b = register_org(organization_name="Beta LLC")
    vendor = create_vendor(admin_a)
    create_po(admin_a, vendor["id"])
    invoice = _upload(client, admin_a, upload_invoice, **PRICE_VARIANCE_OVERRIDES)
    alert_id = invoice["alerts"][0]["id"]

    assert client.get(f"{API}/risk/alerts", headers=admin_b["headers"]).json()["total"] == 0
    assert client.get(f"{API}/risk/alerts/{alert_id}", headers=admin_b["headers"]).status_code == 404
    assert client.patch(f"{API}/risk/alerts/{alert_id}", json={"status": "dismissed"}, headers=admin_b["headers"]).status_code == 404
    assert client.get(f"{API}/risk/alerts/{uuid.uuid4()}", headers=admin_a["headers"]).status_code == 404
