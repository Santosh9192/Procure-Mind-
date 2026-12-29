"""Dashboard aggregates for the signed-in organization."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.dashboard import DashboardSummary
from app.services import dashboard_service

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
}


@router.get(
    "/summary",
    response_model=DashboardSummary,
    summary="Get invoice, spend, alert, vendor, PO discrepancy and investigation aggregates",
    responses=_AUTH_ERRORS,
)
def dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardSummary:
    return dashboard_service.summary(db, organization_id=current_user.organization_id)
