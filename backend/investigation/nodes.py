"""Agent nodes for the controlled investigation workflow.

Findings are built from real tool results. The local model may write the summary
and the recommendation, but every output is validated; invalid output falls back
to a deterministic, grounded result. No node can change business records.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import select

from app.models.enums import EvidenceType, InvestigationStatus, ReportStatus, ReportType
from app.models.investigation import Evidence
from app.models.report import Report
from investigation import llm
from investigation.context import InvestigationContext, utc_now
from investigation.state import (
    SEVERITY_ORDER,
    AgentStepRecord,
    Finding,
    InvestigationState,
    RecommendationRecord,
    SourceRef,
)
from investigation.validation import validate_recommendation, validate_synthesis

logger = logging.getLogger("procuremind.investigation")

NodeResult = tuple[dict[str, Any], str, str]
Node = Callable[[InvestigationState], NodeResult]

_SEVERITY_TO_FINDING = {
    "low": "low",
    "medium": "medium",
    "high": "high",
    "critical": "critical",
}
_EVIDENCE_TYPE = {
    "invoice": EvidenceType.INVOICE,
    "invoice_item": EvidenceType.INVOICE,
    "risk_alert": EvidenceType.ALERT,
    "knowledge_document": EvidenceType.DOCUMENT,
    "model_output": EvidenceType.MODEL_OUTPUT,
}
_MAX_LLM_FINDINGS = 12


def _ref(
    source_type: str,
    source_id: str,
    label: str,
    *,
    field: str | None = None,
    page_number: int | None = None,
) -> SourceRef:
    return {
        "source_type": source_type,
        "source_id": source_id,
        "label": label,
        "field": field,
        "page_number": page_number,
    }


def _finding(
    *,
    category: str,
    title: str,
    detail: str,
    severity: str,
    confidence: float,
    source_refs: list[SourceRef],
) -> Finding:
    return {
        "finding_id": "",
        "category": category,
        "title": title[:255],
        "detail": detail[:4000],
        "severity": severity,
        "confidence": round(max(0.0, min(1.0, confidence)), 3),
        "source_refs": source_refs,
    }


# ---------------------------------------------------------------------------
# Supervisor
# ---------------------------------------------------------------------------


def supervisor(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    if state.get("next_sequence", 1) > state.get("max_steps", 20):
        return (
            {
                "status": "failed",
                "warnings": state.get("warnings", [])
                + ["The maximum number of workflow steps was reached."],
            },
            "Step limit reached before the workflow could finish.",
            "failed",
        )
    details = ctx.call_tool("get_invoice_details", invoice_id=uuid.UUID(state["invoice_id"]))
    alert = state.get("alert", {})
    return (
        {
            "status": "running",
            "invoice": details["invoice"],
            "vendor": details["vendor"],
            "purchase_order": details["purchase_order"],
            "findings": state.get("findings", []),
        },
        (
            f"Plan ready for invoice {details['invoice']['invoice_number']} and alert "
            f"'{alert.get('title', 'risk alert')}'. Next: invoice, vendor, purchase order, documents."
        ),
        "completed",
    )


def route_after_supervisor(state: InvestigationState) -> str:
    return "end" if state.get("status") == "failed" else "invoice_analysis"


# ---------------------------------------------------------------------------
# Invoice analysis
# ---------------------------------------------------------------------------


def invoice_analysis(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    invoice_id = uuid.UUID(state["invoice_id"])
    details = ctx.call_tool("get_invoice_details", invoice_id=invoice_id)
    risk = ctx.call_tool("get_risk_analysis", invoice_id=invoice_id)
    duplicates = ctx.call_tool("detect_duplicate_invoice", invoice_id=invoice_id)

    findings: list[Finding] = []
    invoice_ref = _ref(
        "invoice", str(invoice_id), f"Invoice {details['invoice']['invoice_number']}"
    )
    for alert in details["alerts"]:
        severity = _SEVERITY_TO_FINDING.get(alert["severity"], "medium")
        observed = alert.get("observed_value") or "not recorded"
        expected = alert.get("expected_value") or "not recorded"
        detail = (
            f"{alert.get('explanation') or alert['title']} "
            f"Observed: {observed}. Expected: {expected}."
        )
        findings.append(
            _finding(
                category=str(alert["category"]),
                title=f"Risk alert: {alert['title']}",
                detail=detail,
                severity=severity,
                confidence=0.9,
                source_refs=[
                    _ref(
                        "risk_alert",
                        alert["id"],
                        f"Alert {alert['rule_id']}",
                        field=alert["rule_id"],
                    ),
                    invoice_ref,
                ],
            )
        )

    if risk.get("available") and (
        risk.get("risk_level") in ("high", "critical")
        or risk.get("is_fraud_signal")
        or risk.get("is_anomaly")
    ):
        model = risk.get("model") or {}
        findings.append(
            _finding(
                category="model_risk",
                title="Machine-learning risk signal",
                detail=(
                    f"The saved model assessed fraud probability "
                    f"{risk.get('fraud_probability')} (threshold {risk.get('fraud_threshold')}) "
                    f"and anomaly score {risk.get('anomaly_score')} "
                    f"(threshold {risk.get('anomaly_threshold')}). "
                    f"Risk level: {risk.get('risk_level')}. "
                    "This is a statistical signal, not a finding of fraud."
                ),
                severity="high" if risk.get("risk_level") in ("high", "critical") else "medium",
                confidence=0.7,
                source_refs=[
                    invoice_ref,
                    _ref(
                        "model_output",
                        str(model.get("version") or model.get("name") or "active_model"),
                        f"Model {model.get('name')} {model.get('version')}",
                    ),
                ],
            )
        )

    for duplicate in duplicates.get("duplicates", []):
        findings.append(
            _finding(
                category="duplicate",
                title="Possible duplicate invoice",
                detail=(
                    f"Invoice {duplicate['invoice_number']} dated {duplicate['invoice_date']} "
                    f"with total {duplicate['total_amount']} looks like a duplicate "
                    f"({duplicate['reason']})."
                ),
                severity="high",
                confidence=0.85,
                source_refs=[
                    invoice_ref,
                    _ref(
                        "invoice",
                        duplicate["invoice_id"],
                        f"Invoice {duplicate['invoice_number']}",
                    ),
                ],
            )
        )

    if not findings:
        findings.append(
            _finding(
                category="invoice",
                title="No invoice-level risk indicators",
                detail=(
                    f"Invoice {details['invoice']['invoice_number']} for "
                    f"{details['invoice']['total_amount']} {details['invoice']['currency']} "
                    f"has match status {details['invoice']['match_status']} and no stored alerts."
                ),
                severity="info",
                confidence=0.8,
                source_refs=[invoice_ref],
            )
        )

    return (
        {
            "invoice": details["invoice"],
            "vendor": details["vendor"],
            "risk": risk,
            "findings": state.get("findings", []) + findings,
        },
        (
            f"Invoice analysis added {len(findings)} finding(s) from "
            f"{len(details['alerts'])} alert(s), {duplicates['duplicate_count']} duplicate check(s) "
            f"and the saved ML model."
        ),
        "completed",
    )


# ---------------------------------------------------------------------------
# Vendor analysis
# ---------------------------------------------------------------------------


def vendor_analysis(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    history = ctx.call_tool("get_vendor_history", vendor_id=uuid.UUID(state["vendor_id"]))
    vendor = history["vendor"]
    findings: list[Finding] = []
    vendor_ref = _ref("vendor", vendor["id"], f"Vendor {vendor['name']}")

    if vendor["status"] != "active":
        findings.append(
            _finding(
                category="vendor",
                title=f"Vendor status is {vendor['status'].replace('_', ' ')}",
                detail=(
                    f"Vendor {vendor['name']} ({vendor['code']}) has status "
                    f"{vendor['status'].replace('_', ' ')}."
                ),
                severity="high" if vendor["status"] == "blocked" else "medium",
                confidence=0.9,
                source_refs=[vendor_ref],
            )
        )

    now = datetime.now(timezone.utc)
    for change in history["profile_changes"]:
        if change["field"] not in ("bank_account", "bank_name", "tax_id", "name", "status"):
            continue
        try:
            changed_at = datetime.fromisoformat(change["changed_at"])
        except (TypeError, ValueError):
            continue
        if now - changed_at > timedelta(days=365):
            continue
        severity = "high" if change["field"] in ("bank_account", "bank_name") else "medium"
        findings.append(
            _finding(
                category="vendor_profile",
                title=f"Vendor {change['field'].replace('_', ' ')} changed",
                detail=(
                    f"Vendor {vendor['name']} {change['field'].replace('_', ' ')} changed from "
                    f"'{change['old_value'] or 'empty'}' to '{change['new_value'] or 'empty'}' "
                    f"on {change['changed_at'][:10]} (source: {change['source']})."
                ),
                severity=severity,
                confidence=0.85,
                source_refs=[
                    _ref(
                        "vendor_profile_change",
                        change["id"],
                        f"{change['field']} change",
                        field=change["field"],
                    ),
                    vendor_ref,
                ],
            )
        )

    if history["share_of_org_invoices_12m_pct"] >= 50 and history["invoice_count_12m"] >= 5:
        findings.append(
            _finding(
                category="vendor",
                title="High vendor invoice concentration",
                detail=(
                    f"Vendor {vendor['name']} accounts for "
                    f"{history['share_of_org_invoices_12m_pct']}% of invoice value in the last "
                    f"12 months ({history['invoice_count_12m']} invoice(s), total "
                    f"{history['invoice_total_12m']})."
                ),
                severity="medium",
                confidence=0.75,
                source_refs=[vendor_ref],
            )
        )

    if history["first_invoice_date"]:
        try:
            first = datetime.fromisoformat(history["first_invoice_date"]).date()
        except ValueError:
            first = None
        if first is not None and (now.date() - first).days <= 90:
            findings.append(
                _finding(
                    category="vendor",
                    title="New vendor",
                    detail=(
                        f"The first invoice for vendor {vendor['name']} is dated "
                        f"{history['first_invoice_date']}, which is within 90 days."
                    ),
                    severity="medium",
                    confidence=0.8,
                    source_refs=[vendor_ref],
                )
            )

    if history["open_alert_count"] > 0:
        findings.append(
            _finding(
                category="vendor",
                title="Open vendor risk alerts",
                detail=(
                    f"Vendor {vendor['name']} has {history['open_alert_count']} open or active "
                    "risk alert(s) in the alert register."
                ),
                severity="medium",
                confidence=0.8,
                source_refs=[vendor_ref],
            )
        )

    if not findings:
        findings.append(
            _finding(
                category="vendor",
                title="Vendor history reviewed",
                detail=(
                    f"Vendor {vendor['name']} is {vendor['status']} with "
                    f"{history['invoice_count_12m']} invoice(s) in the last 12 months. "
                    "No profile, status or concentration concern was found."
                ),
                severity="info",
                confidence=0.8,
                source_refs=[vendor_ref],
            )
        )

    return (
        {
            "vendor": vendor,
            "findings": state.get("findings", []) + findings,
        },
        f"Vendor analysis reviewed {history['invoice_count_12m']} invoice(s) and added {len(findings)} finding(s).",
        "completed",
    )


# ---------------------------------------------------------------------------
# Purchase order matching
# ---------------------------------------------------------------------------


def purchase_order_matching(
    ctx: InvestigationContext, state: InvestigationState
) -> NodeResult:
    comparison = ctx.call_tool(
        "compare_purchase_order", invoice_id=uuid.UUID(state["invoice_id"])
    )
    po = comparison.get("purchase_order")
    invoice_ref = _ref(
        "invoice", state["invoice_id"], f"Invoice {state['invoice']['invoice_number']}"
    )
    refs = [invoice_ref]
    if po:
        refs.append(_ref("purchase_order", po["id"], f"Purchase order {po['po_number']}"))

    findings: list[Finding] = []
    severity_by_code = {
        "missing_purchase_order": "high",
        "vendor_mismatch": "high",
        "amount_exceeded": "high",
        "quantity_exceeded": "medium",
        "unit_price_variance": "medium",
        "unmatched_line": "medium",
    }
    for issue in comparison.get("issues", []):
        findings.append(
            _finding(
                category="purchase_order",
                title=f"Purchase order issue: {issue['code'].replace('_', ' ')}",
                detail=issue["message"],
                severity=severity_by_code.get(issue["code"], "medium"),
                confidence=0.9,
                source_refs=refs,
            )
        )

    if not findings:
        po_label = po["po_number"] if po else "no purchase order"
        findings.append(
            _finding(
                category="purchase_order",
                title="Purchase order comparison matched",
                detail=(
                    f"Invoice {state['invoice']['invoice_number']} matches {po_label}. "
                    f"Totals: {json.dumps(comparison.get('totals', {}), sort_keys=True)}."
                ),
                severity="info",
                confidence=0.9,
                source_refs=refs,
            )
        )

    return (
        {
            "purchase_order": po or {},
            "findings": state.get("findings", []) + findings,
        },
        f"Purchase order comparison finished with status {comparison['status']} and {len(findings)} finding(s).",
        "completed",
    )


# ---------------------------------------------------------------------------
# Procurement document retrieval
# ---------------------------------------------------------------------------


def _document_query(state: InvestigationState) -> str:
    alert = state.get("alert", {})
    category = str(alert.get("category", ""))
    if category == "duplicate":
        return "duplicate invoice payment control and invoice approval policy"
    if category == "matching":
        return "three-way match purchase order invoice payment policy"
    if category in ("vendor", "vendor_profile"):
        return "vendor verification bank account change and anti-fraud policy"
    if category == "procurement":
        return "procurement approval limits and purchase order policy"
    return "procurement approval policy anti-fraud invoice controls"


def evidence_retrieval(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    query = _document_query(state)
    result = ctx.call_tool(
        "search_procurement_documents",
        query=query,
        limit=ctx.settings.agent_retrieval_top_k,
    )
    documents = result.get("documents", [])
    findings: list[Finding] = []
    warnings = list(state.get("warnings", []))
    if result.get("error"):
        warnings.append(f"Document retrieval was unavailable: {result['error']}")
    if not documents:
        warnings.append("No procurement document matched this investigation. Policy evidence is absent.")

    for document in documents:
        findings.append(
            _finding(
                category="policy",
                title=f"Policy reference: {document['title']}",
                detail=(
                    f"Retrieved from {document['title']} (page {document['page_number']}, "
                    f"category {document['category']}, relevance {document['relevance']}): "
                    f"{document['excerpt']}"
                ),
                severity="info",
                confidence=round(float(document["relevance"]), 3),
                source_refs=[
                    _ref(
                        "knowledge_document",
                        document["document_id"],
                        f"{document['title']} page {document['page_number']}",
                        field=document["category"],
                        page_number=document["page_number"],
                    )
                ],
            )
        )

    return (
        {
            "documents": documents,
            "findings": state.get("findings", []) + findings,
            "warnings": warnings,
        },
        f"Retrieved {len(documents)} procurement document chunk(s) and added {len(findings)} reference finding(s).",
        "completed",
    )


# ---------------------------------------------------------------------------
# Evidence aggregation
# ---------------------------------------------------------------------------


def evidence_aggregation(
    ctx: InvestigationContext, state: InvestigationState
) -> NodeResult:
    unique: list[Finding] = []
    seen: set[tuple[str, str, str]] = set()
    for finding in state.get("findings", []):
        first_source = finding["source_refs"][0]["source_id"] if finding["source_refs"] else ""
        key = (finding["category"], finding["title"], first_source)
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    unique.sort(
        key=lambda item: (-SEVERITY_ORDER.get(item["severity"], 0), item["category"], item["title"])
    )
    unique = unique[: ctx.settings.agent_max_findings]
    for index, finding in enumerate(unique, start=1):
        finding["finding_id"] = f"F-{index:03d}"

    existing = list(
        ctx.db.scalars(
            select(Evidence).where(
                Evidence.organization_id == ctx.investigation.organization_id,
                Evidence.investigation_id == ctx.investigation.id,
            )
        ).all()
    )
    existing_keys = {
        (
            row.title,
            ((row.locator or {}).get("sources") or [{}])[0].get("source_id", ""),
        )
        for row in existing
    }
    added = 0
    for finding in unique:
        first = finding["source_refs"][0] if finding["source_refs"] else {}
        key = (finding["title"][:255], first.get("source_id", ""))
        if key in existing_keys:
            continue
        evidence_type = _EVIDENCE_TYPE.get(first.get("source_type", ""), EvidenceType.NOTE)
        ctx.db.add(
            Evidence(
                organization_id=ctx.investigation.organization_id,
                investigation_id=ctx.investigation.id,
                evidence_type=evidence_type,
                title=finding["title"][:255],
                content=finding["detail"],
                locator={
                    "finding_id": finding["finding_id"],
                    "sources": finding["source_refs"],
                    "generated_by": "investigation_agents",
                    "run_id": str(ctx.run.id),
                },
                collected_by_user_id=ctx.actor_id,
            )
        )
        existing_keys.add(key)
        added += 1
    ctx.db.flush()

    return (
        {"findings": unique},
        f"Aggregated {len(unique)} finding(s) and saved {added} new evidence record(s).",
        "completed",
    )


# ---------------------------------------------------------------------------
# Investigation synthesis
# ---------------------------------------------------------------------------

_SYNTHESIS_SYSTEM = """You summarise a procurement investigation.
Use only the findings in the input. Do not invent facts, names, amounts, clauses,
documents or IDs. Every finding id you cite must exist. Every number you write must
appear in the findings. Do not copy the placeholder text in the example.
Return only JSON:
{"summary": "<two factual sentences about the findings>", "finding_ids": ["F-001"], "confidence": 0.0}
"""


def _deterministic_summary(findings: list[Finding]) -> str:
    if not findings:
        return "The workflow found no risk indicators for this invoice."
    highest = max(SEVERITY_ORDER.get(item["severity"], 0) for item in findings)
    labels = {value: key for key, value in SEVERITY_ORDER.items()}
    titles = "; ".join(item["title"] for item in findings[:8])
    return (
        f"The workflow recorded {len(findings)} finding(s) with highest severity "
        f"{labels.get(highest, 'info')}. Main findings: {titles}."
    )


def _llm_findings_payload(findings: list[Finding]) -> str:
    return json.dumps(
        [
            {
                "finding_id": item["finding_id"],
                "category": item["category"],
                "title": item["title"],
                "detail": item["detail"],
                "severity": item["severity"],
            }
            for item in findings[:_MAX_LLM_FINDINGS]
        ],
        ensure_ascii=True,
    )


def synthesis(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    findings = state.get("findings", [])
    if not findings:
        summary = _deterministic_summary(findings)
        return (
            {
                "synthesis": {
                    "summary": summary,
                    "finding_ids": [],
                    "method": "deterministic",
                    "confidence": 0.5,
                }
            },
            "No findings to synthesize.",
            "completed",
        )

    warnings = list(state.get("warnings", []))
    payload: dict[str, Any] | None = None
    reason: str | None = None
    try:
        payload = llm.complete_json(
            system_prompt=_SYNTHESIS_SYSTEM,
            user_prompt=(
                "Findings:\n"
                f"{_llm_findings_payload(findings)}\n\n"
                "Write a factual summary of at most 900 characters."
            ),
            settings=ctx.settings,
        )
    except llm.InvestigationLLMTimeout:
        reason = "The local model timed out during synthesis."
    except llm.InvestigationLLMUnavailable as exc:
        reason = f"Local model synthesis was unavailable: {exc}"
    except llm.InvestigationLLMError as exc:
        reason = f"Local model synthesis returned invalid JSON: {exc}"

    if payload is not None:
        parsed, reason = validate_synthesis(payload, findings)
        if parsed is not None:
            return (
                {
                    "synthesis": {
                        "summary": parsed.summary,
                        "finding_ids": parsed.finding_ids,
                        "method": "llm",
                        "confidence": parsed.confidence,
                    },
                    "warnings": warnings,
                },
                f"Synthesis used the validated local model output with {len(parsed.finding_ids)} finding id(s).",
                "completed",
            )

    if reason:
        warnings.append(f"Synthesis fallback: {reason}")
    return (
        {
            "synthesis": {
                "summary": _deterministic_summary(findings),
                "finding_ids": [item["finding_id"] for item in findings[:10]],
                "method": "deterministic",
                "confidence": 0.6,
            },
            "warnings": warnings,
        },
        "Synthesis used the deterministic grounded summary.",
        "degraded" if reason else "completed",
    )


# ---------------------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------------------

_RECOMMENDATION_SYSTEM = """You recommend next steps for a procurement investigation.
Use only the given findings. You cannot execute anything. Payments, bank changes,
deletions and approvals are forbidden. Every action needs human approval.
Allowed actions: hold_invoice, request_supporting_documents, escalate_to_manager,
review_vendor_master, no_action.
Return only JSON:
{"recommendation": "short text", "risk_level": "low|medium|high|critical",
 "actions": [{"action": "hold_invoice", "reason": "why", "finding_ids": ["F-001"]}],
 "requires_human_approval": true}
"""


def _severity_risk_level(findings: list[Finding]) -> str:
    highest = max((SEVERITY_ORDER.get(item["severity"], 0) for item in findings), default=0)
    if highest >= SEVERITY_ORDER["critical"]:
        return "critical"
    if highest >= SEVERITY_ORDER["high"]:
        return "high"
    if highest >= SEVERITY_ORDER["medium"]:
        return "medium"
    return "low"


def _deterministic_recommendation(findings: list[Finding]) -> RecommendationRecord:
    actions: dict[str, dict[str, Any]] = {}

    def add(action: str, reason: str, items: list[Finding]) -> None:
        ids = [item["finding_id"] for item in items]
        if action in actions:
            actions[action]["finding_ids"] = sorted(set(actions[action]["finding_ids"] + ids))
            return
        actions[action] = {"action": action, "reason": reason, "finding_ids": ids}

    for finding in findings:
        category = finding["category"]
        if category in ("duplicate", "purchase_order"):
            add(
                "hold_invoice",
                "Invoice and purchase order checks raised findings. Hold the invoice until a human reviews it.",
                [finding],
            )
        if category == "vendor_profile":
            add(
                "review_vendor_master",
                "A recent vendor profile change needs verification against the vendor master.",
                [finding],
            )
        if category == "policy" or category == "purchase_order":
            add(
                "request_supporting_documents",
                "The investigation found a document or purchase order gap. Request the missing support.",
                [finding],
            )
        if finding["severity"] in ("high", "critical"):
            add(
                "escalate_to_manager",
                "A high-severity finding needs procurement management review.",
                [finding],
            )
    if not actions:
        add(
            "no_action",
            "No finding needs a control action. Keep the invoice in normal review.",
            findings[:1],
        )
    reason = (
        "The findings are advisory. A human must approve every action before any invoice "
        "is held, escalated or changed."
    )
    return {
        "recommendation": reason,
        "risk_level": _severity_risk_level(findings),
        "actions": list(actions.values())[:5],
        "requires_human_approval": True,
    }


def recommendation(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    findings = state.get("findings", [])
    deterministic = _deterministic_recommendation(findings)
    if not findings:
        return (
            {"recommendation": deterministic, "requires_human_approval": True},
            "No findings; recommendation is no action.",
            "completed",
        )

    warnings = list(state.get("warnings", []))
    payload: dict[str, Any] | None = None
    reason: str | None = None
    try:
        payload = llm.complete_json(
            system_prompt=_RECOMMENDATION_SYSTEM,
            user_prompt=(
                f"Findings:\n{_llm_findings_payload(findings)}\n\n"
                "Recommend the smallest safe set of actions. Never approve or pay."
            ),
            settings=ctx.settings,
        )
    except llm.InvestigationLLMTimeout:
        reason = "The local model timed out during recommendation."
    except llm.InvestigationLLMUnavailable as exc:
        reason = f"Local model recommendation was unavailable: {exc}"
    except llm.InvestigationLLMError as exc:
        reason = f"Local model recommendation returned invalid JSON: {exc}"

    if payload is not None:
        parsed, reason = validate_recommendation(payload, findings)
        if parsed is not None:
            return (
                {
                    "recommendation": {
                        "recommendation": parsed.recommendation,
                        "risk_level": parsed.risk_level,
                        "actions": [action.model_dump() for action in parsed.actions],
                        "requires_human_approval": True,
                    },
                    "requires_human_approval": True,
                    "warnings": warnings,
                },
                f"Recommendation used the validated local model output with {len(parsed.actions)} action(s).",
                "completed",
            )

    if reason:
        warnings.append(f"Recommendation fallback: {reason}")
    return (
        {
            "recommendation": deterministic,
            "requires_human_approval": True,
            "warnings": warnings,
        },
        "Recommendation used the deterministic rule-based fallback. Human approval is required.",
        "degraded" if reason else "completed",
    )


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------


def _report_markdown(state: InvestigationState) -> str:
    synthesis_record = state.get("synthesis", {})
    recommendation_record = state.get("recommendation", {})
    findings = state.get("findings", [])
    lines = [
        f"# Investigation report: {state.get('title', 'Procurement investigation')}",
        "",
        "## Summary",
        synthesis_record.get("summary", "No summary available."),
        "",
        f"Evidence status: {synthesis_record.get('method', 'deterministic')} synthesis, "
        f"{len(findings)} finding(s).",
        "",
        "## Findings",
    ]
    for finding in findings:
        lines.extend(
            [
                f"### {finding['finding_id']} - {finding['title']} ({finding['severity']})",
                finding["detail"],
                "Sources:",
            ]
        )
        for source in finding["source_refs"]:
            page = f", page {source['page_number']}" if source.get("page_number") else ""
            lines.append(
                f"- {source['label']} ({source['source_type']} id {source['source_id']}{page})"
            )
        lines.append("")

    lines.extend(["## Recommendation", recommendation_record.get("recommendation", "")])
    for action in recommendation_record.get("actions", []):
        lines.append(
            f"- {action['action']} (findings: {', '.join(action.get('finding_ids', [])) or 'none'}): "
            f"{action['reason']}"
        )
    lines.extend(
        [
            "",
            "Risk level: " + str(recommendation_record.get("risk_level", "unknown")),
            "",
            "## Human approval",
            "This report is a draft. A human reviewer must approve or reject the recommendation.",
            "The agents did not pay, approve, delete or change any record.",
            "",
            "## Workflow steps",
        ]
    )
    for step in state.get("steps", []):
        lines.append(
            f"- {step['sequence']}. {step['agent']} ({step['status']}): {step['summary']}"
        )
    return "\n".join(lines)


def report_generation(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    report = Report(
        organization_id=ctx.investigation.organization_id,
        investigation_id=ctx.investigation.id,
        created_by_user_id=ctx.actor_id,
        title=f"Investigation report: {state.get('title', 'Procurement investigation')}"[:255],
        report_type=ReportType.INVESTIGATION,
        status=ReportStatus.DRAFT,
        summary=state.get("synthesis", {}).get("summary"),
        content=_report_markdown(state),
    )
    ctx.db.add(report)
    ctx.db.flush()
    record = {
        "id": str(report.id),
        "title": report.title,
        "status": str(report.status),
        "summary": report.summary or "",
        "content": report.content or "",
    }
    ctx.investigation.status = InvestigationStatus.PENDING_APPROVAL
    return (
        {"report": record},
        f"Draft report {report.id} created with {len(state.get('findings', []))} cited finding(s).",
        "completed",
    )


# ---------------------------------------------------------------------------
# Human review gate and audit logging
# ---------------------------------------------------------------------------


def human_review(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    ctx.investigation.status = InvestigationStatus.PENDING_APPROVAL
    return (
        {
            "status": "awaiting_review",
            "requires_human_approval": True,
        },
        "Workflow paused. A human reviewer must approve or reject the recommendation.",
        "completed",
    )


def audit_logging(ctx: InvestigationContext, state: InvestigationState) -> NodeResult:
    ctx.record_audit(
        action="investigation.workflow_completed",
        description="The investigation workflow finished and is waiting for human review.",
        metadata={
            "run_id": str(ctx.run.id),
            "step_count": len(state.get("steps", [])),
            "tool_call_count": len(state.get("tool_calls", [])),
            "finding_ids": [item["finding_id"] for item in state.get("findings", [])],
            "evidence_count": len(state.get("findings", [])),
            "report_id": state.get("report", {}).get("id"),
            "risk_level": state.get("recommendation", {}).get("risk_level"),
        },
    )
    return (
        {"status": "awaiting_review"},
        "Audit event recorded for the completed workflow.",
        "completed",
    )


# ---------------------------------------------------------------------------
# Instrumentation
# ---------------------------------------------------------------------------


def instrument(ctx: InvestigationContext, agent: str, function: Node) -> Node:
    def wrapped(state: InvestigationState) -> dict[str, Any]:
        ctx.begin_step()
        started = utc_now()
        if state.get("next_sequence", 1) > state.get("max_steps", 20):
            update: dict[str, Any] = {
                "status": "failed",
                "warnings": state.get("warnings", [])
                + ["The maximum number of workflow steps was reached."],
            }
            summary = "Step limit reached; the agent did not run."
            status = "failed"
            error: str | None = "max_steps_exceeded"
        else:
            try:
                update, summary, status = function(state)
                error = None
            except Exception as exc:  # keep the workflow alive and persist the failure
                logger.exception(
                    "investigation.agent_failed",
                    extra={"event": "investigation.agent_failed", "agent": agent},
                )
                update = {
                    "warnings": state.get("warnings", [])
                    + [f"Agent {agent} failed: {str(exc)[:300]}"],
                    "status": state.get("status", "running"),
                }
                summary = f"The {agent} agent failed and the workflow continued with a warning."
                status = "failed"
                error = str(exc)[:500]
        finished = utc_now()
        record = ctx.finish_step(
            agent=agent,
            summary=summary,
            status=status,
            started_at=started,
            finished_at=finished,
            error=error,
            output={"summary": summary, "state_keys": sorted(update.keys())},
        )
        merged = {**state, **update}
        merged["steps"] = state.get("steps", []) + [record]
        merged["tool_calls"] = state.get("tool_calls", []) + record["tool_calls"]
        merged["next_sequence"] = state.get("next_sequence", 1) + 1
        merged["current_agent"] = agent
        ctx.persist_state(merged)
        return merged

    return wrapped
