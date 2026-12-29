"""Create, run, inspect and review controlled agentic investigations."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ServiceUnavailableError, UnprocessableError
from app.models.enums import (
    AlertSeverity,
    EvidenceType,
    InvestigationRunStatus,
    InvestigationStatus,
    Priority,
    ReportStatus,
)
from app.models.investigation import Evidence, Investigation, InvestigationRun, InvestigationStep
from app.models.report import Report
from app.models.risk_alert import RiskAlert
from app.models.user import User
from app.services import audit_service, risk_service
from app.services.audit_service import AuditContext
from investigation.context import InvestigationContext
from investigation.graph import build_graph

logger = logging.getLogger("procuremind.investigation")

_PRIORITY_BY_SEVERITY = {
    AlertSeverity.LOW: Priority.LOW,
    AlertSeverity.MEDIUM: Priority.MEDIUM,
    AlertSeverity.HIGH: Priority.HIGH,
    AlertSeverity.CRITICAL: Priority.CRITICAL,
}

AGENT_SEQUENCE = (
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
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_investigation(
    db: Session, *, organization_id: uuid.UUID, investigation_id: uuid.UUID
) -> Investigation:
    investigation = db.scalar(
        select(Investigation).where(
            Investigation.id == investigation_id,
            Investigation.organization_id == organization_id,
        )
    )
    if investigation is None:
        raise NotFoundError("Investigation not found.", code="investigation_not_found")
    return investigation


def latest_run(db: Session, *, investigation_id: uuid.UUID) -> InvestigationRun | None:
    return db.scalar(
        select(InvestigationRun)
        .where(InvestigationRun.investigation_id == investigation_id)
        .order_by(InvestigationRun.created_at.desc(), InvestigationRun.id.desc())
        .limit(1)
    )


def _alert_for(db: Session, *, organization_id: uuid.UUID, alert_id: uuid.UUID) -> RiskAlert:
    return risk_service.get_alert(db, organization_id=organization_id, alert_id=alert_id)


def create_investigation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    alert_id: uuid.UUID,
    title: str | None = None,
    description: str | None = None,
    context: AuditContext | None = None,
) -> Investigation:
    alert = _alert_for(db, organization_id=organization_id, alert_id=alert_id)
    if alert.invoice_id is None:
        raise UnprocessableError(
            "The alert must reference an invoice to start an investigation.",
            code="alert_without_invoice",
        )
    existing = db.scalar(
        select(Investigation).where(
            Investigation.organization_id == organization_id,
            Investigation.risk_alert_id == alert.id,
            Investigation.status.not_in([InvestigationStatus.CLOSED, InvestigationStatus.CANCELLED]),
        )
    )
    if existing is not None:
        raise ConflictError(
            "An open investigation already exists for this alert.",
            code="investigation_exists",
            details={"investigation_id": str(existing.id)},
        )
    investigation = Investigation(
        organization_id=organization_id,
        title=(title or f"Investigation: {alert.title}")[:255],
        description=(description or alert.description or alert.title)[:4000],
        status=InvestigationStatus.OPEN,
        priority=_PRIORITY_BY_SEVERITY.get(alert.severity, Priority.MEDIUM),
        risk_alert_id=alert.id,
        created_by_user_id=actor.id,
    )
    db.add(investigation)
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="investigation.created",
        entity_type="investigation",
        entity_id=investigation.id,
        description=f"Investigation '{investigation.title}' was created from risk alert {alert.rule_id}.",
        metadata={"alert_id": str(alert.id), "invoice_id": str(alert.invoice_id)},
        context=context,
    )
    db.commit()
    db.refresh(investigation)
    return investigation


def list_investigations(
    db: Session,
    *,
    organization_id: uuid.UUID,
    status: InvestigationStatus | None = None,
    limit: int,
    offset: int,
) -> tuple[list[Investigation], int]:
    filters = [Investigation.organization_id == organization_id]
    if status is not None:
        filters.append(Investigation.status == status)
    total = db.scalar(select(func.count()).select_from(Investigation).where(*filters)) or 0
    rows = db.scalars(
        select(Investigation)
        .where(*filters)
        .order_by(Investigation.created_at.desc(), Investigation.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def list_evidence(
    db: Session, *, organization_id: uuid.UUID, investigation_id: uuid.UUID
) -> list[Evidence]:
    _get_investigation(db, organization_id=organization_id, investigation_id=investigation_id)
    return list(
        db.scalars(
            select(Evidence)
            .where(
                Evidence.organization_id == organization_id,
                Evidence.investigation_id == investigation_id,
            )
            .order_by(Evidence.created_at, Evidence.id)
        ).all()
    )


def investigation_detail(
    db: Session,
    *,
    organization_id: uuid.UUID,
    investigation_id: uuid.UUID,
) -> dict[str, Any]:
    investigation = _get_investigation(
        db, organization_id=organization_id, investigation_id=investigation_id
    )
    run = latest_run(db, investigation_id=investigation.id)
    steps: list[InvestigationStep] = []
    state: dict[str, Any] = {}
    if run is not None:
        state = run.state or {}
        steps = list(
            db.scalars(
                select(InvestigationStep)
                .where(InvestigationStep.run_id == run.id)
                .order_by(InvestigationStep.sequence)
            ).all()
        )
    evidence_count = (
        db.scalar(
            select(func.count()).select_from(Evidence).where(
                Evidence.organization_id == organization_id,
                Evidence.investigation_id == investigation.id,
            )
        )
        or 0
    )
    alert = db.get(RiskAlert, investigation.risk_alert_id) if investigation.risk_alert_id else None
    return {
        "investigation": investigation,
        "alert": alert,
        "run": run,
        "steps": steps,
        "state": state,
        "findings": state.get("findings", []),
        "synthesis": state.get("synthesis"),
        "recommendation": state.get("recommendation"),
        "report": state.get("report"),
        "tool_calls": state.get("tool_calls", []),
        "warnings": state.get("warnings", []),
        "requires_human_approval": bool(state.get("requires_human_approval", False)),
        "evidence_count": int(evidence_count),
    }


def run_investigation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    investigation_id: uuid.UUID,
    context: AuditContext | None = None,
) -> dict[str, Any]:
    investigation = _get_investigation(
        db, organization_id=organization_id, investigation_id=investigation_id
    )
    if investigation.status in (InvestigationStatus.CLOSED, InvestigationStatus.CANCELLED):
        raise ConflictError(
            "A closed investigation cannot be run again.", code="investigation_closed"
        )
    previous = latest_run(db, investigation_id=investigation.id)
    if previous is not None and previous.status == InvestigationRunStatus.AWAITING_REVIEW:
        return investigation_detail(
            db, organization_id=organization_id, investigation_id=investigation.id
        )
    if previous is not None and previous.status == InvestigationRunStatus.RUNNING:
        raise ConflictError(
            "This investigation is already running.", code="investigation_running"
        )
    if investigation.risk_alert_id is None:
        raise UnprocessableError(
            "The investigation has no risk alert.", code="investigation_without_alert"
        )
    alert = _alert_for(db, organization_id=organization_id, alert_id=investigation.risk_alert_id)
    if alert.invoice_id is None:
        raise UnprocessableError(
            "The risk alert has no invoice.", code="alert_without_invoice"
        )

    settings = get_settings()
    run = InvestigationRun(
        organization_id=organization_id,
        investigation_id=investigation.id,
        triggered_by_user_id=actor.id,
        status=InvestigationRunStatus.RUNNING,
        model=settings.ollama_model,
        started_at=_now(),
    )
    investigation.status = InvestigationStatus.IN_PROGRESS
    db.add(run)
    db.flush()

    initial_state = {
        "investigation_id": str(investigation.id),
        "organization_id": str(organization_id),
        "alert_id": str(alert.id),
        "invoice_id": str(alert.invoice_id),
        "vendor_id": str(alert.vendor_id) if alert.vendor_id else "",
        "title": investigation.title,
        "alert": {
            "id": str(alert.id),
            "title": alert.title,
            "category": str(alert.category),
            "severity": str(alert.severity),
            "rule_id": alert.rule_id,
        },
        "status": "running",
        "current_agent": "supervisor",
        "next_sequence": 1,
        "max_steps": settings.agent_max_steps,
        "findings": [],
        "steps": [],
        "tool_calls": [],
        "warnings": [],
        "requires_human_approval": False,
    }
    run.state = initial_state
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="investigation.run_started",
        entity_type="investigation",
        entity_id=investigation.id,
        description=f"Workflow run started for '{investigation.title}'.",
        metadata={"run_id": str(run.id), "agent_sequence": list(AGENT_SEQUENCE)},
        context=context,
    )
    db.flush()

    ctx = InvestigationContext(
        db,
        investigation=investigation,
        run=run,
        settings=settings,
        actor_id=actor.id,
        audit_context=context,
    )
    try:
        graph = build_graph(ctx)
        final_state = graph.invoke(
            initial_state,
            config={"recursion_limit": max(12, settings.agent_max_steps * 2 + 5)},
        )
    except Exception as exc:
        logger.exception(
            "investigation.workflow_failed",
            extra={"event": "investigation.workflow_failed", "run_id": str(run.id)},
        )
        run.status = InvestigationRunStatus.FAILED
        run.error = str(exc)[:2000]
        run.completed_at = _now()
        run.state = {**initial_state, "status": "failed", "warnings": [str(exc)[:300]]}
        investigation.status = InvestigationStatus.OPEN
        audit_service.record(
            db,
            organization_id=organization_id,
            actor_user_id=actor.id,
            action="investigation.run_failed",
            entity_type="investigation",
            entity_id=investigation.id,
            description=f"Workflow run for '{investigation.title}' failed.",
            metadata={"run_id": str(run.id), "error": str(exc)[:500]},
            context=context,
        )
        db.commit()
        raise ServiceUnavailableError(
            "The investigation workflow failed. The run and its steps were saved.",
            code="workflow_failed",
        ) from exc

    if final_state.get("status") == "failed":
        run.status = InvestigationRunStatus.FAILED
        run.error = "The workflow stopped before completion."
        run.completed_at = _now()
        run.state = final_state
        investigation.status = InvestigationStatus.OPEN
        db.commit()
        raise ServiceUnavailableError(
            "The investigation workflow stopped before completion.",
            code="workflow_incomplete",
        )

    run.state = final_state
    run.status = InvestigationRunStatus.AWAITING_REVIEW
    run.current_step = "human_review"
    run.completed_at = _now()
    investigation.status = InvestigationStatus.PENDING_APPROVAL
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="investigation.run_completed",
        entity_type="investigation",
        entity_id=investigation.id,
        description=f"Workflow run for '{investigation.title}' finished and awaits human review.",
        metadata={
            "run_id": str(run.id),
            "step_count": len(final_state.get("steps", [])),
            "tool_call_count": len(final_state.get("tool_calls", [])),
            "finding_count": len(final_state.get("findings", [])),
            "risk_level": (final_state.get("recommendation") or {}).get("risk_level"),
        },
        context=context,
    )
    db.commit()
    return investigation_detail(
        db, organization_id=organization_id, investigation_id=investigation.id
    )


def review_investigation(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    investigation_id: uuid.UUID,
    decision: str,
    note: str | None,
    context: AuditContext | None = None,
) -> dict[str, Any]:
    investigation = _get_investigation(
        db, organization_id=organization_id, investigation_id=investigation_id
    )
    run = latest_run(db, investigation_id=investigation.id)
    if run is None or run.status != InvestigationRunStatus.AWAITING_REVIEW:
        raise ConflictError(
            "This investigation has no workflow run that is waiting for review.",
            code="review_not_pending",
        )
    state = run.state or {}
    report = None
    report_id = (state.get("report") or {}).get("id")
    if report_id:
        try:
            report = db.get(Report, uuid.UUID(report_id))
        except ValueError:
            report = None
    if decision not in ("approve", "reject"):
        raise UnprocessableError("Decision must be approve or reject.", code="invalid_decision")

    if decision == "approve":
        investigation.status = InvestigationStatus.CLOSED
        investigation.conclusion = (note or (state.get("synthesis") or {}).get("summary") or "")[:4000]
        investigation.closed_at = _now()
        run.status = InvestigationRunStatus.COMPLETED
        if report is not None:
            report.status = ReportStatus.APPROVED
            report.approved_by_user_id = actor.id
            report.approved_at = _now()
        action = "investigation.approved"
        description = f"Investigation '{investigation.title}' was approved and closed by a human."
    else:
        investigation.status = InvestigationStatus.OPEN
        run.status = InvestigationRunStatus.REJECTED
        if report is not None:
            report.status = ReportStatus.DRAFT
        action = "investigation.rejected"
        description = f"The recommendation for '{investigation.title}' was rejected by a human."

    if report is not None:
        # Keep the persisted graph state in step with the human decision.
        state.setdefault("report", {})["status"] = str(report.status)
        run.state = {**state}

    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action=action,
        entity_type="investigation",
        entity_id=investigation.id,
        description=description,
        metadata={
            "run_id": str(run.id),
            "report_id": str(report.id) if report is not None else None,
            "note": note,
            "consequential_action": "close_investigation" if decision == "approve" else None,
        },
        context=context,
    )
    db.commit()
    return investigation_detail(
        db, organization_id=organization_id, investigation_id=investigation.id
    )
