"""Audit log endpoints, scoped to the caller's organization."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.audit_log import AuditLogListResponse, AuditLogRead
from app.schemas.common import ErrorResponse
from app.services import audit_service

router = APIRouter()


@router.get(
    "",
    response_model=AuditLogListResponse,
    summary="List audit log entries in your organization (admin and auditor)",
    responses={
        401: {"model": ErrorResponse, "description": "Not authenticated"},
        403: {"model": ErrorResponse, "description": "Missing permission"},
    },
)
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None, max_length=100, description="Filter by action name"),
    current_user: User = Depends(require_permission(Permission.AUDIT_READ)),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    logs, total = audit_service.list_logs(
        db,
        organization_id=current_user.organization_id,
        limit=limit,
        offset=offset,
        action=action,
    )
    return AuditLogListResponse(
        items=[AuditLogRead.model_validate(log) for log in logs],
        total=total,
        limit=limit,
        offset=offset,
    )
