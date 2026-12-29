"""Typed LangGraph state for the investigation workflow."""

from __future__ import annotations

from typing import TypedDict

SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


class SourceRef(TypedDict, total=False):
    """A pointer to a real database row or a retrieved document page."""

    source_type: str
    source_id: str
    label: str
    field: str | None
    page_number: int | None


class Finding(TypedDict):
    finding_id: str
    category: str
    title: str
    detail: str
    severity: str
    confidence: float
    source_refs: list[SourceRef]


class ToolCallRecord(TypedDict):
    tool: str
    arguments: dict[str, str]
    status: str
    duration_ms: int
    result_summary: str
    error: str | None


class AgentStepRecord(TypedDict):
    sequence: int
    agent: str
    status: str
    summary: str
    tool_calls: list[ToolCallRecord]
    started_at: str
    finished_at: str
    duration_ms: int
    error: str | None


class SynthesisRecord(TypedDict):
    summary: str
    finding_ids: list[str]
    method: str
    confidence: float


class RecommendedActionRecord(TypedDict):
    action: str
    reason: str
    finding_ids: list[str]


class RecommendationRecord(TypedDict):
    recommendation: str
    risk_level: str
    actions: list[RecommendedActionRecord]
    requires_human_approval: bool


class ReportRecord(TypedDict):
    id: str
    title: str
    status: str
    summary: str
    content: str


class InvestigationState(TypedDict, total=False):
    investigation_id: str
    organization_id: str
    alert_id: str
    invoice_id: str
    vendor_id: str
    title: str
    alert: dict
    status: str
    current_agent: str
    next_sequence: int
    max_steps: int
    invoice: dict
    vendor: dict
    purchase_order: dict
    risk: dict
    documents: list[dict]
    findings: list[Finding]
    steps: list[AgentStepRecord]
    tool_calls: list[ToolCallRecord]
    warnings: list[str]
    synthesis: SynthesisRecord
    recommendation: RecommendationRecord
    report: ReportRecord
    requires_human_approval: bool
