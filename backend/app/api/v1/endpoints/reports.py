"""Investigation report listing endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import ReportStatus
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.report import ReportDetail, ReportListResponse, ReportRead
from app.services import report_service

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


@router.get(
    "",
    response_model=ReportListResponse,
    summary="List investigation reports",
    responses=_AUTH_ERRORS,
)
def list_reports(
    status_filter: ReportStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.REPORTS_READ)),
    db: Session = Depends(get_db),
) -> ReportListResponse:
    rows, total = report_service.list_reports(
        db,
        organization_id=current_user.organization_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return ReportListResponse(
        items=[ReportRead.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{report_id}",
    response_model=ReportDetail,
    summary="Get a report with its full grounded content",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Report not found"}},
)
def get_report(
    report_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.REPORTS_READ)),
    db: Session = Depends(get_db),
) -> ReportDetail:
    report = report_service.get_report(
        db, organization_id=current_user.organization_id, report_id=report_id
    )
    return ReportDetail.model_validate(report)
