"""Organization profile endpoints, scoped to the caller's organization."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.organization import OrganizationRead, OrganizationUpdate
from app.services import organization_service
from app.services.audit_service import AuditContext

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


@router.get(
    "/current",
    response_model=OrganizationRead,
    summary="Get the caller's organization",
    responses=_AUTH_ERRORS,
)
def get_current_organization(
    current_user: User = Depends(require_permission(Permission.ORGANIZATION_READ)),
    db: Session = Depends(get_db),
) -> OrganizationRead:
    organization = organization_service.get_current(db, organization_id=current_user.organization_id)
    return OrganizationRead.model_validate(organization)


@router.patch(
    "/current",
    response_model=OrganizationRead,
    summary="Update the caller's organization (admin only)",
    responses={**_AUTH_ERRORS, 422: {"model": ErrorResponse, "description": "Validation error"}},
)
def update_current_organization(
    payload: OrganizationUpdate,
    current_user: User = Depends(require_permission(Permission.ORGANIZATION_UPDATE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> OrganizationRead:
    organization = organization_service.update_current(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        payload=payload,
        context=context,
    )
    return OrganizationRead.model_validate(organization)
