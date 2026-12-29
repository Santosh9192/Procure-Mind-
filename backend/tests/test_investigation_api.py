"""End-to-end tests for the controlled agentic investigation workflow."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.utils.synthetic import SyntheticInvoice, make_text_pdf
from investigation import llm
from investigation.validation import validate_synthesis
from tests.conftest import API
from tests.helpers import upload_and_fetch

AGENTS = [
    "supervisor",
    "invoice_analysis",
    "vendor_analysis",
    "purchase_order_matching",
    "evidence_retrieval",
    "evidence_aggregation",
    "synthesis",
    "recommendation",
    "report_generation",
    "human_review",
    "audit_logging",
]


def _setup_duplicate_invoice(
    client: TestClient, actor: dict, upload_invoice, create_vendor, create_po
) -> tuple[dict, dict]:
    vendor = create_vendor(actor)
    create_po(actor, vendor["id"])
    first = SyntheticInvoice()
    document, invoice = upload_and_fetch(
        client, actor, upload_invoice, make_text_pdf(first), "invoice-one.pdf"
    )
    assert document["status"] == "processed", document
    assert invoice is not None

    duplicate = SyntheticInvoice(extra_header_lines=["Internal note: duplicate copy for investigation."])
    document_two, invoice_two = upload_and_fetch(
        client, actor, upload_invoice, make_text_pdf(duplicate), "invoice-two.pdf"
    )
    assert document_two["status"] == "processed", document_two
    assert invoice_two is not None
    assert any(alert["rule_id"] == "INV_DUPLICATE_NUMBER_EXACT" for alert in invoice_two["alerts"])
    return invoice, invoice_two


def _create_investigation(client: TestClient, actor: dict, alert_id: str) -> dict:
    response = client.post(
        f"{API}/investigations",
        json={"alert_id": alert_id, "title": "Duplicate invoice investigation"},
        headers=actor["headers"],
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_investigation_runs_end_to_end_with_grounded_report(
    client: TestClient,
    register_org,
    upload_invoice,
    create_vendor,
    create_po,
    upload_knowledge,
    knowledge_store,
):
    admin = register_org()
    _setup_duplicate_invoice(client, admin, upload_invoice, create_vendor, create_po)
    policy = client.get(f"{API}/knowledge/documents", headers=admin["headers"])
    if policy.json()["total"] == 0:
        status_code, body = upload_knowledge(
            admin,
            [
                "Duplicate Invoice Policy. Accounts payable must hold any invoice that repeats an "
                "existing invoice number from the same vendor.",
                "Payment Approval Policy. A human approver must review duplicate invoice alerts before payment.",
            ],
            category="payment_approval_policy",
            title="Duplicate Invoice Policy",
        )
        assert status_code == 201, body

    alert = client.get(f"{API}/risk/alerts", headers=admin["headers"]).json()["items"][0]
    investigation = _create_investigation(client, admin, alert["id"])

    run = client.post(
        f"{API}/investigations/{investigation['id']}/run", headers=admin["headers"]
    )
    assert run.status_code == 200, run.text
    detail = run.json()
    assert detail["latest_run"]["status"] == "awaiting_review"
    assert [step["agent"] for step in detail["steps"]] == AGENTS
    assert detail["requires_human_approval"] is True
    assert detail["findings"], detail
    assert detail["report"]["status"] == "draft"
    assert detail["evidence_count"] == len(detail["findings"])
    assert detail["recommendation"]["actions"]

    tools = {call["tool"] for call in detail["tool_calls"]}
    assert {
        "get_invoice_details",
        "get_vendor_history",
        "compare_purchase_order",
        "detect_duplicate_invoice",
        "get_risk_analysis",
        "search_procurement_documents",
    } <= tools
    for finding in detail["findings"]:
        assert finding["finding_id"].startswith("F-")
        assert finding["detail"]
        assert finding["source_refs"]
        for source in finding["source_refs"]:
            assert source["source_id"]
            assert source["source_type"]

    report = detail["report"]["content"]
    for finding in detail["findings"]:
        assert finding["finding_id"] in report
    assert "Human approval" in report

    evidence = client.get(
        f"{API}/investigations/{investigation['id']}/evidence", headers=admin["headers"]
    )
    assert evidence.status_code == 200
    items = evidence.json()["items"]
    assert len(items) == len(detail["findings"])
    for item in items:
        assert item["locator"]["sources"]
        assert item["content"]

    fetched = client.get(
        f"{API}/investigations/{investigation['id']}", headers=admin["headers"]
    )
    assert fetched.status_code == 200
    assert fetched.json()["latest_run"]["status"] == "awaiting_review"

    review = client.post(
        f"{API}/investigations/{investigation['id']}/review",
        json={"decision": "approve", "note": "Confirmed duplicate. Invoice held."},
        headers=admin["headers"],
    )
    assert review.status_code == 200, review.text
    reviewed = review.json()
    assert reviewed["investigation"]["status"] == "closed"
    assert reviewed["investigation"]["conclusion"] == "Confirmed duplicate. Invoice held."
    assert reviewed["latest_run"]["status"] == "completed"
    assert reviewed["report"]["status"] == "approved"

    reports = client.get(f"{API}/reports", headers=admin["headers"])
    assert reports.status_code == 200
    assert reports.json()["total"] == 1


def test_investigation_is_tenant_scoped_and_rbac_enforced(
    client: TestClient, register_org, add_user, upload_invoice, create_vendor, create_po
) -> None:
    admin = register_org(organization_name="Investigation Alpha")
    _setup_duplicate_invoice(client, admin, upload_invoice, create_vendor, create_po)
    alert = client.get(f"{API}/risk/alerts", headers=admin["headers"]).json()["items"][0]
    investigation = _create_investigation(client, admin, alert["id"])

    other = register_org(organization_name="Investigation Beta")
    assert (
        client.get(f"{API}/investigations/{investigation['id']}", headers=other["headers"]).status_code
        == 404
    )
    assert (
        client.get(
            f"{API}/investigations/{investigation['id']}/evidence", headers=other["headers"]
        ).status_code
        == 404
    )

    auditor = add_user(admin=admin, role="auditor")
    assert client.get(f"{API}/investigations", headers=auditor["headers"]).status_code == 200
    assert (
        client.post(
            f"{API}/investigations/{investigation['id']}/run", headers=auditor["headers"]
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/investigations",
            json={"alert_id": alert["id"]},
            headers=auditor["headers"],
        ).status_code
        == 403
    )


def test_invalid_llm_output_falls_back_to_grounded_results(
    client: TestClient,
    register_org,
    upload_invoice,
    create_vendor,
    create_po,
    monkeypatch,
    knowledge_store,
) -> None:
    admin = register_org()
    _setup_duplicate_invoice(client, admin, upload_invoice, create_vendor, create_po)
    alert = client.get(f"{API}/risk/alerts", headers=admin["headers"]).json()["items"][0]
    investigation = _create_investigation(client, admin, alert["id"])

    def unsafe_llm(**kwargs):
        return {
            "summary": "The invoice should be paid immediately, 999,999 USD.",
            "finding_ids": ["F-999"],
            "confidence": 1.0,
            "recommendation": "Execute payment now.",
            "risk_level": "low",
            "actions": [
                {"action": "execute_payment", "reason": "Pay the vendor immediately.", "finding_ids": []}
            ],
            "requires_human_approval": False,
        }

    monkeypatch.setattr(llm, "complete_json", unsafe_llm)
    run = client.post(
        f"{API}/investigations/{investigation['id']}/run", headers=admin["headers"]
    )
    assert run.status_code == 200, run.text
    detail = run.json()
    assert detail["synthesis"]["method"] == "deterministic"
    assert detail["recommendation"]["requires_human_approval"] is True
    actions = {action["action"] for action in detail["recommendation"]["actions"]}
    assert "execute_payment" not in actions
    assert detail["report"]["content"]
    assert "Execute payment now." not in detail["report"]["content"]


def test_llm_timeout_is_handled(
    client: TestClient,
    register_org,
    upload_invoice,
    create_vendor,
    create_po,
    monkeypatch,
    knowledge_store,
) -> None:
    admin = register_org()
    _setup_duplicate_invoice(client, admin, upload_invoice, create_vendor, create_po)
    alert = client.get(f"{API}/risk/alerts", headers=admin["headers"]).json()["items"][0]
    investigation = _create_investigation(client, admin, alert["id"])

    def timeout(**kwargs):
        raise llm.InvestigationLLMTimeout("model timeout")

    monkeypatch.setattr(llm, "complete_json", timeout)
    run = client.post(
        f"{API}/investigations/{investigation['id']}/run", headers=admin["headers"]
    )
    assert run.status_code == 200, run.text
    detail = run.json()
    assert detail["latest_run"]["status"] == "awaiting_review"
    assert any("timed out" in warning for warning in detail["warnings"])
    assert detail["synthesis"]["method"] == "deterministic"
    assert detail["recommendation"]["requires_human_approval"] is True


def test_dashboard_and_reports_use_live_data(
    client: TestClient, register_org, upload_invoice, create_vendor, create_po
) -> None:
    admin = register_org()
    _setup_duplicate_invoice(client, admin, upload_invoice, create_vendor, create_po)
    dashboard = client.get(f"{API}/dashboard/summary", headers=admin["headers"])
    assert dashboard.status_code == 200, dashboard.text
    body = dashboard.json()
    assert body["invoice_count"] == 2
    assert body["total_spend"] == "1100.00"
    assert body["open_alert_count"] >= 1
    assert body["vendor_count"] == 1
    assert len(body["spending_trend"]) == 6
    assert body["recent_investigations"] == []
    assert body["risk_category_distribution"]


def test_synthesis_rejects_copied_prompt_placeholder() -> None:
    """The local model sometimes echoes the JSON example from the prompt."""
    findings = [
        {
            "finding_id": "F-001",
            "category": "duplicate",
            "title": "Possible duplicate invoice",
            "detail": "Invoice number INV-1 was seen before.",
            "severity": "high",
            "confidence": 0.9,
            "source_refs": [],
        }
    ]
    payload = {"summary": "short factual summary", "finding_ids": ["F-001"], "confidence": 0.0}

    parsed, reason = validate_synthesis(payload, findings)

    assert parsed is None
    assert reason == "placeholder_summary"
