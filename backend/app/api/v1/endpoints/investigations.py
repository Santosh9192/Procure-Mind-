"""Agentic investigation endpoints: create, run, inspect evidence and review."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import InvestigationStatus
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.investigation import (
    AgentStepRead,
    EvidenceListResponse,
    EvidenceRead,
    FindingRead,
    InvestigationCreateRequest,
    InvestigationDetailResponse,
    InvestigationListItem,
    InvestigationListResponse,
    InvestigationQueueResponse,
    InvestigationRead,
    InvestigationReviewRequest,
    InvestigationRunRead,
    RecommendationRead,
    ReportRecordRead,
    SynthesisRead,
)
from app.services import investigation_service
from app.services.audit_service import AuditContext

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


def _detail_response(detail: dict[str, Any]) -> InvestigationDetailResponse:
    investigation = detail["investigation"]
    run = detail["run"]
    alert = detail["alert"]
    report = detail.get("report")
    synthesis = detail.get("synthesis")
    recommendation = detail.get("recommendation")
    return InvestigationDetailResponse(
        investigation=InvestigationRead.model_validate(investigation),
        alert=(
            {
                "id": str(alert.id),
                "rule_id": alert.rule_id,
                "title": alert.title,
                "category": str(alert.category),
                "severity": str(alert.severity),
                "status": str(alert.status),
                "explanation": alert.description,
                "observed_value": alert.observed_value,
                "expected_value": alert.expected_value,
                "difference": alert.difference,
                "invoice_id": str(alert.invoice_id) if alert.invoice_id else None,
            }
            if alert is not None
            else None
        ),
        latest_run=InvestigationRunRead.model_validate(run) if run is not None else None,
        steps=[AgentStepRead.model_validate(step) for step in detail["steps"]],
        findings=[FindingRead.model_validate(item) for item in detail["findings"]],
        synthesis=SynthesisRead.model_validate(synthesis) if synthesis else None,
        recommendation=RecommendationRead.model_validate(recommendation) if recommendation else None,
        report=ReportRecordRead.model_validate(report) if report else None,
        tool_calls=detail.get("tool_calls", []),
        warnings=detail.get("warnings", []),
        requires_human_approval=bool(detail.get("requires_human_approval")),
        evidence_count=int(detail.get("evidence_count", 0)),
    )


@router.post(
    "",
    response_model=InvestigationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an investigation from a risk alert",
    responses={**_AUTH_ERRORS, 409: {"model": ErrorResponse, "description": "Open investigation exists"}},
)
def create_investigation(
    payload: InvestigationCreateRequest,
    current_user: User = Depends(require_permission(Permission.INVESTIGATIONS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> InvestigationRead:
    investigation = investigation_service.create_investigation(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        alert_id=payload.alert_id,
        title=payload.title,
        description=payload.description,
        context=context,
    )
    return InvestigationRead.model_validate(investigation)


@router.get(
    "",
    response_model=InvestigationQueueResponse,
    summary="List investigations with latest run status",
    responses=_AUTH_ERRORS,
)
def list_investigations(
    status_filter: InvestigationStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.INVESTIGATIONS_READ)),
    db: Session = Depends(get_db),
) -> InvestigationQueueResponse:
    rows, total = investigation_service.list_investigations(
        db,
        organization_id=current_user.organization_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    items: list[InvestigationListItem] = []
    for investigation in rows:
        run = investigation_service.latest_run(db, investigation_id=investigation.id)
        state = (run.state or {}) if run is not None else {}
        items.append(
            InvestigationListItem(
                **InvestigationRead.model_validate(investigation).model_dump(),
                latest_run_status=run.status if run is not None else None,
                latest_risk_level=(state.get("recommendation") or {}).get("risk_level"),
                finding_count=len(state.get("findings", [])),
            )
        )
    return InvestigationQueueResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/{investigation_id}",
    response_model=InvestigationDetailResponse,
    summary="Get investigation state, agent steps, findings, recommendation and draft report",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Investigation not found"}},
)
def get_investigation(
    investigation_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVESTIGATIONS_READ)),
    db: Session = Depends(get_db),
) -> InvestigationDetailResponse:
    detail = investigation_service.investigation_detail(
        db,
        organization_id=current_user.organization_id,
        investigation_id=investigation_id,
    )
    return _detail_response(detail)


@router.post(
    "/{investigation_id}/run",
    response_model=InvestigationDetailResponse,
    summary="Run the controlled agent workflow",
    description=(
        "Runs supervisor, invoice, vendor, purchase order, document retrieval, evidence, "
        "synthesis, recommendation, report and human-review-gate steps. Agents use read-only "
        "tools. The run stops and waits for a human decision."
    ),
    responses={**_AUTH_ERRORS, 409: {"model": ErrorResponse, "description": "Run conflict"}},
)
def run_investigation(
    investigation_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVESTIGATIONS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> InvestigationDetailResponse:
    detail = investigation_service.run_investigation(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        investigation_id=investigation_id,
        context=context,
    )
    return _detail_response(detail)


@router.get(
    "/{investigation_id}/evidence",
    response_model=EvidenceListResponse,
    summary="List saved investigation evidence with traceable source references",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Investigation not found"}},
)
def list_investigation_evidence(
    investigation_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVESTIGATIONS_READ)),
    db: Session = Depends(get_db),
) -> EvidenceListResponse:
    rows = investigation_service.list_evidence(
        db,
        organization_id=current_user.organization_id,
        investigation_id=investigation_id,
    )
    return EvidenceListResponse(
        items=[EvidenceRead.model_validate(row) for row in rows], total=len(rows)
    )


@router.post(
    "/{investigation_id}/review",
    response_model=InvestigationDetailResponse,
    summary="Approve or reject the recommendation (human review gate)",
    responses={**_AUTH_ERRORS, 409: {"model": ErrorResponse, "description": "No review pending"}},
)
def review_investigation(
    investigation_id: uuid.UUID,
    payload: InvestigationReviewRequest,
    current_user: User = Depends(require_permission(Permission.INVESTIGATIONS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> InvestigationDetailResponse:
    detail = investigation_service.review_investigation(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        investigation_id=investigation_id,
        decision=payload.decision,
        note=payload.note,
        context=context,
    )
    return _detail_response(detail)
