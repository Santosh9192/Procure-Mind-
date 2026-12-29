"""Request/response schemas for agentic investigations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    InvestigationRunStatus,
    InvestigationStatus,
    InvestigationStepStatus,
    Priority,
)


class InvestigationCreateRequest(BaseModel):
    alert_id: uuid.UUID
    title: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=4000)


class InvestigationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    title: str
    description: str | None
    status: InvestigationStatus
    priority: Priority
    risk_alert_id: uuid.UUID | None
    assigned_to_user_id: uuid.UUID | None
    created_by_user_id: uuid.UUID | None
    conclusion: str | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class InvestigationRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: InvestigationRunStatus
    current_step: str | None
    model: str | None
    error: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class AgentStepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sequence: int
    agent: str
    status: InvestigationStepStatus
    summary: str | None
    tool_calls: list[dict[str, Any]]
    duration_ms: int
    started_at: datetime
    finished_at: datetime
    error: str | None


class SourceRefRead(BaseModel):
    source_type: str
    source_id: str
    label: str
    field: str | None = None
    page_number: int | None = None


class FindingRead(BaseModel):
    finding_id: str
    category: str
    title: str
    detail: str
    severity: str
    confidence: float
    source_refs: list[SourceRefRead]


class SynthesisRead(BaseModel):
    summary: str
    finding_ids: list[str]
    method: str
    confidence: float


class RecommendedActionRead(BaseModel):
    action: str
    reason: str
    finding_ids: list[str]


class RecommendationRead(BaseModel):
    recommendation: str
    risk_level: str
    actions: list[RecommendedActionRead]
    requires_human_approval: bool


class ReportRecordRead(BaseModel):
    id: str
    title: str
    status: str
    summary: str
    content: str


class InvestigationDetailResponse(BaseModel):
    investigation: InvestigationRead
    alert: dict[str, Any] | None
    latest_run: InvestigationRunRead | None
    steps: list[AgentStepRead]
    findings: list[FindingRead]
    synthesis: SynthesisRead | None
    recommendation: RecommendationRead | None
    report: ReportRecordRead | None
    tool_calls: list[dict[str, Any]]
    warnings: list[str]
    requires_human_approval: bool
    evidence_count: int


class InvestigationListResponse(BaseModel):
    items: list[InvestigationRead]
    total: int
    limit: int
    offset: int


class EvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    investigation_id: uuid.UUID
    evidence_type: str
    title: str
    content: str | None
    locator: dict[str, Any]
    collected_by_user_id: uuid.UUID | None
    created_at: datetime


class EvidenceListResponse(BaseModel):
    items: list[EvidenceRead]
    total: int


class InvestigationReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(default=None, max_length=2000)


class InvestigationListItem(InvestigationRead):
    latest_run_status: InvestigationRunStatus | None = None
    latest_risk_level: str | None = None
    finding_count: int = 0


class InvestigationQueueResponse(BaseModel):
    items: list[InvestigationListItem]
    total: int
    limit: int
    offset: int
