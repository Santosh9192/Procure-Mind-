"""Risk rule configuration and risk alert endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import AlertCategory, AlertSeverity, AlertStatus
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.risk import (
    AlertStatusUpdateRequest,
    RiskAlertListResponse,
    RiskAlertRead,
    RuleListResponse,
    RuleRead,
    RuleUpdateRequest,
)
from app.services import risk_rules, risk_service
from app.services.audit_service import AuditContext

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


@router.get(
    "/rules",
    response_model=RuleListResponse,
    summary="List deterministic risk rules with the effective configuration",
    responses=_AUTH_ERRORS,
)
def list_rules(
    current_user: User = Depends(require_permission(Permission.ALERTS_READ)),
    db: Session = Depends(get_db),
) -> RuleListResponse:
    rules = risk_rules.list_rules(db, current_user.organization_id)
    return RuleListResponse(items=[RuleRead.from_effective(rule) for rule in rules])


@router.patch(
    "/rules/{rule_id}",
    response_model=RuleRead,
    summary="Configure a risk rule (enable/disable, severity, parameters)",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Unknown rule"}, 422: {"model": ErrorResponse, "description": "Invalid parameter"}},
)
def update_rule(
    rule_id: str,
    payload: RuleUpdateRequest,
    current_user: User = Depends(require_permission(Permission.ALERTS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> RuleRead:
    rule = risk_rules.update_rule(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        rule_id=rule_id,
        payload=payload,
        context=context,
    )
    return RuleRead.from_effective(rule)


@router.get(
    "/alerts",
    response_model=RiskAlertListResponse,
    summary="List and filter risk alerts",
    responses=_AUTH_ERRORS,
)
def list_alerts(
    status_filter: AlertStatus | None = Query(default=None, alias="status"),
    severity: AlertSeverity | None = Query(default=None),
    rule_id: str | None = Query(default=None, max_length=64),
    category: AlertCategory | None = Query(default=None),
    invoice_id: uuid.UUID | None = Query(default=None),
    vendor_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.ALERTS_READ)),
    db: Session = Depends(get_db),
) -> RiskAlertListResponse:
    alerts, total = risk_service.list_alerts(
        db,
        organization_id=current_user.organization_id,
        status=status_filter,
        severity=severity,
        rule_id=rule_id,
        category=category,
        invoice_id=invoice_id,
        vendor_id=vendor_id,
        search=search,
        limit=limit,
        offset=offset,
    )
    return RiskAlertListResponse(
        items=[RiskAlertRead.model_validate(alert) for alert in alerts],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/alerts/{alert_id}",
    response_model=RiskAlertRead,
    summary="Get one risk alert",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Alert not found"}},
)
def get_alert(
    alert_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.ALERTS_READ)),
    db: Session = Depends(get_db),
) -> RiskAlertRead:
    alert = risk_service.get_alert(
        db, organization_id=current_user.organization_id, alert_id=alert_id
    )
    return RiskAlertRead.model_validate(alert)


@router.patch(
    "/alerts/{alert_id}",
    response_model=RiskAlertRead,
    summary="Change alert status (acknowledge, investigate, resolve or dismiss)",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Alert not found"}, 409: {"model": ErrorResponse, "description": "Invalid status transition"}},
)
def update_alert(
    alert_id: uuid.UUID,
    payload: AlertStatusUpdateRequest,
    current_user: User = Depends(require_permission(Permission.ALERTS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> RiskAlertRead:
    alert = risk_service.update_alert_status(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        alert_id=alert_id,
        new_status=payload.status,
        note=payload.note,
        context=context,
    )
    return RiskAlertRead.model_validate(alert)
