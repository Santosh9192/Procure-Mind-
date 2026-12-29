"""Vendor management endpoints (organization scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import VendorStatus
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.vendor import (
    VendorCreate,
    VendorListResponse,
    VendorProfileChangeListResponse,
    VendorProfileChangeRead,
    VendorRead,
    VendorUpdate,
)
from app.services import vendor_service
from app.services.audit_service import AuditContext

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


@router.post(
    "",
    response_model=VendorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a vendor",
    responses={**_AUTH_ERRORS, 409: {"model": ErrorResponse, "description": "Vendor code already exists"}, 422: {"model": ErrorResponse, "description": "Validation error"}},
)
def create_vendor(
    payload: VendorCreate,
    current_user: User = Depends(require_permission(Permission.VENDORS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> VendorRead:
    vendor = vendor_service.create_vendor(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        payload=payload,
        context=context,
    )
    return VendorRead.model_validate(vendor)


@router.get(
    "",
    response_model=VendorListResponse,
    summary="List and search vendors",
    responses=_AUTH_ERRORS,
)
def list_vendors(
    search: str | None = Query(default=None, max_length=200),
    status_filter: VendorStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.VENDORS_READ)),
    db: Session = Depends(get_db),
) -> VendorListResponse:
    vendors, total = vendor_service.list_vendors(
        db,
        organization_id=current_user.organization_id,
        search=search,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return VendorListResponse(
        items=[VendorRead.model_validate(vendor) for vendor in vendors],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{vendor_id}",
    response_model=VendorRead,
    summary="Get one vendor",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Vendor not found"}},
)
def get_vendor(
    vendor_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.VENDORS_READ)),
    db: Session = Depends(get_db),
) -> VendorRead:
    vendor = vendor_service.get_vendor(
        db, organization_id=current_user.organization_id, vendor_id=vendor_id
    )
    return VendorRead.model_validate(vendor)


@router.patch(
    "/{vendor_id}",
    response_model=VendorRead,
    summary="Update a vendor (profile changes are recorded in the change history)",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Vendor not found"}, 422: {"model": ErrorResponse, "description": "Validation error"}},
)
def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorUpdate,
    current_user: User = Depends(require_permission(Permission.VENDORS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> VendorRead:
    vendor = vendor_service.update_vendor(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        vendor_id=vendor_id,
        payload=payload,
        context=context,
    )
    return VendorRead.model_validate(vendor)


@router.get(
    "/{vendor_id}/changes",
    response_model=VendorProfileChangeListResponse,
    summary="List profile change history for a vendor",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Vendor not found"}},
)
def list_vendor_changes(
    vendor_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.VENDORS_READ)),
    db: Session = Depends(get_db),
) -> VendorProfileChangeListResponse:
    changes, total = vendor_service.list_profile_changes(
        db,
        organization_id=current_user.organization_id,
        vendor_id=vendor_id,
        limit=limit,
        offset=offset,
    )
    return VendorProfileChangeListResponse(
        items=[VendorProfileChangeRead.model_validate(change) for change in changes],
        total=total,
        limit=limit,
        offset=offset,
    )
