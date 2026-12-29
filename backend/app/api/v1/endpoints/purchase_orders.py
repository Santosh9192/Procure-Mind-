"""Purchase order and line item endpoints (organization scoped)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import PurchaseOrderStatus
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.purchase_order import (
    PurchaseOrderCreate,
    PurchaseOrderDetail,
    PurchaseOrderItemCreate,
    PurchaseOrderItemUpdate,
    PurchaseOrderListResponse,
    PurchaseOrderRead,
    PurchaseOrderUpdate,
)
from app.services import purchase_order_service
from app.services.audit_service import AuditContext

router = APIRouter()

_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
    404: {"model": ErrorResponse, "description": "Not found in your organization"},
    409: {"model": ErrorResponse, "description": "Conflict (duplicate number, not editable, invalid status transition)"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}


@router.post(
    "",
    response_model=PurchaseOrderDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a purchase order with line items",
    responses={k: _ERRORS[k] for k in (401, 403, 404, 409, 422)},
)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    current_user: User = Depends(require_permission(Permission.PURCHASE_ORDERS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> PurchaseOrderDetail:
    po = purchase_order_service.create_po(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        payload=payload,
        context=context,
    )
    return PurchaseOrderDetail.model_validate(po)


@router.get(
    "",
    response_model=PurchaseOrderListResponse,
    summary="List, search and filter purchase orders",
    responses={k: _ERRORS[k] for k in (401, 403)},
)
def list_purchase_orders(
    search: str | None = Query(default=None, max_length=200, description="Matches PO number or vendor name"),
    status_filter: PurchaseOrderStatus | None = Query(default=None, alias="status"),
    vendor_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.PURCHASE_ORDERS_READ)),
    db: Session = Depends(get_db),
) -> PurchaseOrderListResponse:
    orders, total = purchase_order_service.list_pos(
        db,
        organization_id=current_user.organization_id,
        search=search,
        status=status_filter,
        vendor_id=vendor_id,
        limit=limit,
        offset=offset,
    )
    return PurchaseOrderListResponse(
        items=[PurchaseOrderRead.model_validate(po) for po in orders],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{po_id}",
    response_model=PurchaseOrderDetail,
    summary="Get a purchase order with line items",
    responses={k: _ERRORS[k] for k in (401, 403, 404)},
)
def get_purchase_order(
    po_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PURCHASE_ORDERS_READ)),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetail:
    po = purchase_order_service.get_po(
        db, organization_id=current_user.organization_id, po_id=po_id
    )
    return PurchaseOrderDetail.model_validate(po)


@router.patch(
    "/{po_id}",
    response_model=PurchaseOrderDetail,
    summary="Update a purchase order (header fields or status transition)",
    responses={k: _ERRORS[k] for k in (401, 403, 404, 409, 422)},
)
def update_purchase_order(
    po_id: uuid.UUID,
    payload: PurchaseOrderUpdate,
    current_user: User = Depends(require_permission(Permission.PURCHASE_ORDERS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> PurchaseOrderDetail:
    po = purchase_order_service.update_po(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        po_id=po_id,
        payload=payload,
        context=context,
    )
    return PurchaseOrderDetail.model_validate(po)


@router.post(
    "/{po_id}/items",
    response_model=PurchaseOrderDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Add a line item to a draft purchase order",
    responses={k: _ERRORS[k] for k in (401, 403, 404, 409, 422)},
)
def add_purchase_order_item(
    po_id: uuid.UUID,
    payload: PurchaseOrderItemCreate,
    current_user: User = Depends(require_permission(Permission.PURCHASE_ORDERS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> PurchaseOrderDetail:
    po = purchase_order_service.add_item(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        po_id=po_id,
        payload=payload,
        context=context,
    )
    return PurchaseOrderDetail.model_validate(po)


@router.patch(
    "/{po_id}/items/{item_id}",
    response_model=PurchaseOrderDetail,
    summary="Update a line item of a draft purchase order",
    responses={k: _ERRORS[k] for k in (401, 403, 404, 409, 422)},
)
def update_purchase_order_item(
    po_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: PurchaseOrderItemUpdate,
    current_user: User = Depends(require_permission(Permission.PURCHASE_ORDERS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> PurchaseOrderDetail:
    po = purchase_order_service.update_item(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        po_id=po_id,
        item_id=item_id,
        payload=payload,
        context=context,
    )
    return PurchaseOrderDetail.model_validate(po)


@router.delete(
    "/{po_id}/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a line item from a draft purchase order",
    responses={k: _ERRORS[k] for k in (401, 403, 404, 409)},
)
def delete_purchase_order_item(
    po_id: uuid.UUID,
    item_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.PURCHASE_ORDERS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> Response:
    purchase_order_service.delete_item(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        po_id=po_id,
        item_id=item_id,
        context=context,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
