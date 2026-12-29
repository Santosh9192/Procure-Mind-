"""Risk alert persistence, listing and human status decisions."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.enums import AlertCategory, AlertSeverity, AlertStatus
from app.models.invoice import Invoice
from app.models.risk_alert import RiskAlert
from app.models.vendor_profile_change import VendorProfileChange
from app.services import audit_service
from app.services.audit_service import AuditContext

SEVERITY_SCORE: dict[AlertSeverity, Decimal] = {
    AlertSeverity.LOW: Decimal("25.00"),
    AlertSeverity.MEDIUM: Decimal("50.00"),
    AlertSeverity.HIGH: Decimal("75.00"),
    AlertSeverity.CRITICAL: Decimal("100.00"),
}

ALLOWED_STATUS_TRANSITIONS: dict[AlertStatus, set[AlertStatus]] = {
    AlertStatus.OPEN: {AlertStatus.ACKNOWLEDGED, AlertStatus.INVESTIGATING, AlertStatus.RESOLVED, AlertStatus.DISMISSED},
    AlertStatus.ACKNOWLEDGED: {AlertStatus.INVESTIGATING, AlertStatus.RESOLVED, AlertStatus.DISMISSED},
    AlertStatus.INVESTIGATING: {AlertStatus.RESOLVED, AlertStatus.DISMISSED},
    AlertStatus.RESOLVED: set(),
    AlertStatus.DISMISSED: set(),
}


@dataclass(frozen=True)
class AlertDraft:
    rule_id: str
    category: AlertCategory
    severity: AlertSeverity
    title: str
    explanation: str
    observed_value: str | None
    expected_value: str | None
    difference: str | None
    evidence: list[dict[str, Any]]
    subject_key: str = ""
    vendor_id: uuid.UUID | None = None


@dataclass
class InvoiceEvaluation:
    invoice: Invoice
    alerts: list[RiskAlert] = field(default_factory=list)
    rules_triggered: list[str] = field(default_factory=list)


def make_fingerprint(
    organization_id: uuid.UUID, rule_id: str, invoice_id: uuid.UUID | None, subject_key: str = ""
) -> str:
    raw = f"{organization_id}|{rule_id}|{invoice_id or '-'}|{subject_key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def replace_invoice_alerts(
    db: Session, *, organization_id: uuid.UUID, invoice: Invoice, drafts: list[AlertDraft]
) -> list[RiskAlert]:
    """Create or refresh alerts for one invoice. Safe to run again (idempotent).

    - Open alerts are refreshed with the latest values.
    - Alerts already handled by a human (acknowledged, investigating, resolved,
      dismissed) keep their status.
    - Open alerts that no longer apply are deleted.
    """
    existing_rows = db.scalars(
        select(RiskAlert).where(
            RiskAlert.organization_id == organization_id, RiskAlert.invoice_id == invoice.id
        )
    ).all()
    existing = {row.fingerprint: row for row in existing_rows}

    result: list[RiskAlert] = []
    seen: set[str] = set()
    for draft in drafts:
        fingerprint = make_fingerprint(organization_id, draft.rule_id, invoice.id, draft.subject_key)
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        alert = existing.get(fingerprint)
        if alert is None:
            alert = RiskAlert(
                organization_id=organization_id,
                invoice_id=invoice.id,
                vendor_id=draft.vendor_id or invoice.vendor_id,
                rule_id=draft.rule_id,
                alert_type=draft.rule_id,
                category=draft.category,
                title=draft.title[:255],
                description=draft.explanation,
                observed_value=draft.observed_value,
                expected_value=draft.expected_value,
                difference=draft.difference,
                severity=draft.severity,
                score=SEVERITY_SCORE[draft.severity],
                status=AlertStatus.OPEN,
                evidence=draft.evidence,
                fingerprint=fingerprint,
            )
            db.add(alert)
            existing[fingerprint] = alert
        elif alert.status == AlertStatus.OPEN:
            alert.category = draft.category
            alert.title = draft.title[:255]
            alert.description = draft.explanation
            alert.observed_value = draft.observed_value
            alert.expected_value = draft.expected_value
            alert.difference = draft.difference
            alert.severity = draft.severity
            alert.score = SEVERITY_SCORE[draft.severity]
            alert.evidence = draft.evidence
            alert.vendor_id = draft.vendor_id or invoice.vendor_id
        result.append(alert)

    for fingerprint, alert in existing.items():
        if fingerprint not in seen and alert.status == AlertStatus.OPEN:
            db.delete(alert)
    db.flush()
    return result


def list_alerts(
    db: Session,
    *,
    organization_id: uuid.UUID,
    status: AlertStatus | None = None,
    severity: AlertSeverity | None = None,
    rule_id: str | None = None,
    category: AlertCategory | None = None,
    invoice_id: uuid.UUID | None = None,
    vendor_id: uuid.UUID | None = None,
    search: str | None = None,
    limit: int,
    offset: int,
) -> tuple[list[RiskAlert], int]:
    filters = [RiskAlert.organization_id == organization_id]
    if status is not None:
        filters.append(RiskAlert.status == status)
    if severity is not None:
        filters.append(RiskAlert.severity == severity)
    if rule_id:
        filters.append(RiskAlert.rule_id == rule_id)
    if category is not None:
        filters.append(RiskAlert.category == category)
    if invoice_id is not None:
        filters.append(RiskAlert.invoice_id == invoice_id)
    if vendor_id is not None:
        filters.append(RiskAlert.vendor_id == vendor_id)
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(RiskAlert.title.ilike(term), RiskAlert.rule_id.ilike(term), RiskAlert.description.ilike(term)))
    total = db.scalar(select(func.count()).select_from(RiskAlert).where(*filters))
    rows = db.scalars(
        select(RiskAlert)
        .where(*filters)
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total or 0)


def list_invoice_alerts(db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID) -> list[RiskAlert]:
    rows = db.scalars(
        select(RiskAlert)
        .where(RiskAlert.organization_id == organization_id, RiskAlert.invoice_id == invoice_id)
        .order_by(RiskAlert.created_at, RiskAlert.rule_id)
    ).all()
    return list(rows)


def _get_alert_or_404(db: Session, *, organization_id: uuid.UUID, alert_id: uuid.UUID) -> RiskAlert:
    alert = db.scalar(
        select(RiskAlert).where(
            RiskAlert.id == alert_id, RiskAlert.organization_id == organization_id
        )
    )
    if alert is None:
        raise NotFoundError("Risk alert not found.", code="risk_alert_not_found")
    return alert


def get_alert(db: Session, *, organization_id: uuid.UUID, alert_id: uuid.UUID) -> RiskAlert:
    return _get_alert_or_404(db, organization_id=organization_id, alert_id=alert_id)


def update_alert_status(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    alert_id: uuid.UUID,
    new_status: AlertStatus,
    note: str | None,
    context: AuditContext,
) -> RiskAlert:
    alert = _get_alert_or_404(db, organization_id=organization_id, alert_id=alert_id)
    if new_status == alert.status:
        return alert
    allowed = ALLOWED_STATUS_TRANSITIONS.get(alert.status, set())
    if new_status not in allowed:
        raise ConflictError(
            f"An alert cannot move from '{alert.status.value}' to '{new_status.value}'.",
            code="invalid_alert_transition",
        )
    previous = alert.status
    alert.status = new_status
    if new_status in (AlertStatus.RESOLVED, AlertStatus.DISMISSED):
        alert.resolved_by_user_id = actor.id
        alert.resolved_at = datetime.now(timezone.utc)
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="risk_alert.status_changed",
        entity_type="risk_alert",
        entity_id=alert.id,
        description=f"Risk alert {alert.rule_id} moved from '{previous.value}' to '{new_status.value}'.",
        metadata={
            "rule_id": alert.rule_id,
            "invoice_id": str(alert.invoice_id) if alert.invoice_id else None,
            "from": str(previous),
            "to": str(new_status),
            "note": note,
        },
        context=context,
    )
    db.commit()
    db.refresh(alert)
    return alert
