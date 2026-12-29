"""Purchase order management with line items and deterministic totals."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.exceptions import ConflictError, NotFoundError, UnprocessableError
from app.models.enums import PurchaseOrderStatus
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from app.models.vendor import Vendor
from app.schemas.purchase_order import (
    PurchaseOrderCreate,
    PurchaseOrderItemCreate,
    PurchaseOrderItemUpdate,
    PurchaseOrderUpdate,
)
from app.services import audit_service
from app.services.audit_service import AuditContext

ZERO = Decimal("0.00")

ALLOWED_TRANSITIONS: dict[PurchaseOrderStatus, set[PurchaseOrderStatus]] = {
    PurchaseOrderStatus.DRAFT: {PurchaseOrderStatus.ISSUED, PurchaseOrderStatus.CANCELLED},
    PurchaseOrderStatus.ISSUED: {
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
        PurchaseOrderStatus.RECEIVED,
        PurchaseOrderStatus.CLOSED,
        PurchaseOrderStatus.CANCELLED,
    },
    PurchaseOrderStatus.PARTIALLY_RECEIVED: {
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
        PurchaseOrderStatus.RECEIVED,
        PurchaseOrderStatus.CANCELLED,
    },
    PurchaseOrderStatus.RECEIVED: {PurchaseOrderStatus.CLOSED},
    PurchaseOrderStatus.CLOSED: set(),
    PurchaseOrderStatus.CANCELLED: set(),
}


def to_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compute_line_total(quantity: Decimal, unit_price: Decimal) -> Decimal:
    return to_money(quantity * unit_price)


def _recalculate(po: PurchaseOrder) -> None:
    subtotal = sum((item.line_total for item in po.items), Decimal("0"))
    po.subtotal = to_money(subtotal)
    po.total_amount = to_money(po.subtotal + (po.tax_amount or ZERO))


def _get_po_or_404(db: Session, *, organization_id: uuid.UUID, po_id: uuid.UUID) -> PurchaseOrder:
    po = db.scalar(
        select(PurchaseOrder)
        .options(joinedload(PurchaseOrder.vendor), selectinload(PurchaseOrder.items))
        .where(PurchaseOrder.id == po_id, PurchaseOrder.organization_id == organization_id)
        .execution_options(populate_existing=True)
    )
    if po is None:
        raise NotFoundError("Purchase order not found.", code="purchase_order_not_found")
    return po


def get_po(db: Session, *, organization_id: uuid.UUID, po_id: uuid.UUID) -> PurchaseOrder:
    return _get_po_or_404(db, organization_id=organization_id, po_id=po_id)


def list_pos(
    db: Session,
    *,
    organization_id: uuid.UUID,
    search: str | None = None,
    status: PurchaseOrderStatus | None = None,
    vendor_id: uuid.UUID | None = None,
    limit: int,
    offset: int,
) -> tuple[list[PurchaseOrder], int]:
    filters = [PurchaseOrder.organization_id == organization_id]
    if status is not None:
        filters.append(PurchaseOrder.status == status)
    if vendor_id is not None:
        filters.append(PurchaseOrder.vendor_id == vendor_id)
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(PurchaseOrder.po_number.ilike(term), Vendor.name.ilike(term)))
    base = select(PurchaseOrder).join(Vendor, PurchaseOrder.vendor_id == Vendor.id).where(*filters)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(
        base.options(joinedload(PurchaseOrder.vendor))
        .order_by(PurchaseOrder.issue_date.desc(), PurchaseOrder.created_at.desc(), PurchaseOrder.id)
        .limit(limit)
        .offset(offset)
    ).unique().all()
    return list(rows), int(total or 0)


def create_po(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    payload: PurchaseOrderCreate,
    context: AuditContext,
) -> PurchaseOrder:
    vendor = db.scalar(
        select(Vendor).where(Vendor.id == payload.vendor_id, Vendor.organization_id == organization_id)
    )
    if vendor is None:
        raise NotFoundError("Vendor not found.", code="vendor_not_found")
    duplicate = db.scalar(
        select(PurchaseOrder.id).where(
            PurchaseOrder.organization_id == organization_id,
            func.upper(PurchaseOrder.po_number) == payload.po_number.upper(),
        )
    )
    if duplicate is not None:
        raise ConflictError("A purchase order with this number already exists.", code="po_number_exists")
    if payload.expected_delivery_date and payload.expected_delivery_date < payload.issue_date:
        raise UnprocessableError(
            "The expected delivery date cannot be before the issue date.", code="invalid_dates"
        )

    po = PurchaseOrder(
        organization_id=organization_id,
        po_number=payload.po_number,
        vendor_id=vendor.id,
        created_by_user_id=actor.id,
        issue_date=payload.issue_date,
        expected_delivery_date=payload.expected_delivery_date,
        currency=payload.currency,
        tax_amount=to_money(payload.tax_amount),
        notes=payload.notes,
        status=PurchaseOrderStatus.DRAFT,
    )
    for index, item in enumerate(payload.items, start=1):
        po.items.append(
            PurchaseOrderItem(
                line_number=index,
                description=item.description,
                unit_of_measure=item.unit_of_measure,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=compute_line_total(item.quantity, item.unit_price),
            )
        )
    _recalculate(po)
    db.add(po)
    db.flush()
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="purchase_order.created",
        entity_type="purchase_order",
        entity_id=po.id,
        description=f"Purchase order {po.po_number} was created.",
        metadata={
            "po_number": po.po_number,
            "vendor_id": str(vendor.id),
            "total_amount": str(po.total_amount),
            "item_count": len(po.items),
        },
        context=context,
    )
    db.commit()
    return _get_po_or_404(db, organization_id=organization_id, po_id=po.id)


def update_po(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    po_id: uuid.UUID,
    payload: PurchaseOrderUpdate,
    context: AuditContext,
) -> PurchaseOrder:
    po = _get_po_or_404(db, organization_id=organization_id, po_id=po_id)
    data = payload.model_dump(exclude_unset=True)
    changes: dict[str, Any] = {}
    financial_fields = {"issue_date", "expected_delivery_date", "tax_amount"}
    if po.status != PurchaseOrderStatus.DRAFT and financial_fields & set(data):
        raise ConflictError(
            "Dates and tax can change only while the purchase order is a draft.",
            code="po_not_editable",
        )

    new_issue_date: date = data.get("issue_date", po.issue_date)
    new_delivery: date | None = data.get("expected_delivery_date", po.expected_delivery_date)
    if new_delivery is not None and new_delivery < new_issue_date:
        raise UnprocessableError(
            "The expected delivery date cannot be before the issue date.", code="invalid_dates"
        )

    if "status" in data and data["status"] != po.status:
        new_status = PurchaseOrderStatus(data["status"])
        if new_status not in ALLOWED_TRANSITIONS[po.status]:
            raise ConflictError(
                f"A purchase order cannot move from '{po.status.value}' to '{new_status.value}'.",
                code="invalid_status_transition",
            )
        if new_status == PurchaseOrderStatus.ISSUED and not po.items:
            raise ConflictError(
                "A purchase order needs at least one line item before it can be issued.",
                code="po_items_required",
            )
        changes["status"] = {"from": str(po.status), "to": str(new_status)}
        po.status = new_status

    if "issue_date" in data and data["issue_date"] != po.issue_date:
        changes["issue_date"] = {"from": po.issue_date.isoformat(), "to": data["issue_date"].isoformat()}
        po.issue_date = data["issue_date"]
    if "expected_delivery_date" in data and data["expected_delivery_date"] != po.expected_delivery_date:
        changes["expected_delivery_date"] = {
            "from": po.expected_delivery_date.isoformat() if po.expected_delivery_date else None,
            "to": data["expected_delivery_date"].isoformat() if data["expected_delivery_date"] else None,
        }
        po.expected_delivery_date = data["expected_delivery_date"]
    if "tax_amount" in data and to_money(data["tax_amount"]) != po.tax_amount:
        changes["tax_amount"] = {"from": str(po.tax_amount), "to": str(to_money(data["tax_amount"]))}
        po.tax_amount = to_money(data["tax_amount"])
        _recalculate(po)
    if "notes" in data and data["notes"] != po.notes:
        changes["notes"] = {"from": po.notes, "to": data["notes"]}
        po.notes = data["notes"]

    if changes:
        audit_service.record(
            db,
            organization_id=organization_id,
            actor_user_id=actor.id,
            action="purchase_order.updated",
            entity_type="purchase_order",
            entity_id=po.id,
            description=f"Purchase order {po.po_number} was updated.",
            metadata={"changes": changes},
            context=context,
        )
        db.commit()
        po = _get_po_or_404(db, organization_id=organization_id, po_id=po.id)
    return po


def _require_draft(po: PurchaseOrder) -> None:
    if po.status != PurchaseOrderStatus.DRAFT:
        raise ConflictError(
            "Line items can change only while the purchase order is a draft.",
            code="po_not_editable",
        )


def _next_line_number(po: PurchaseOrder) -> int:
    return max((item.line_number for item in po.items), default=0) + 1


def add_item(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    po_id: uuid.UUID,
    payload: PurchaseOrderItemCreate,
    context: AuditContext,
) -> PurchaseOrder:
    po = _get_po_or_404(db, organization_id=organization_id, po_id=po_id)
    _require_draft(po)
    item = PurchaseOrderItem(
        line_number=_next_line_number(po),
        description=payload.description,
        unit_of_measure=payload.unit_of_measure,
        quantity=payload.quantity,
        unit_price=payload.unit_price,
        line_total=compute_line_total(payload.quantity, payload.unit_price),
    )
    po.items.append(item)
    _recalculate(po)
    db.flush()
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="purchase_order.item_added",
        entity_type="purchase_order",
        entity_id=po.id,
        description=f"Line item {item.line_number} was added to purchase order {po.po_number}.",
        metadata={"line_number": item.line_number, "description": item.description, "line_total": str(item.line_total)},
        context=context,
    )
    db.commit()
    return _get_po_or_404(db, organization_id=organization_id, po_id=po.id)


def _get_item_or_404(po: PurchaseOrder, item_id: uuid.UUID) -> PurchaseOrderItem:
    for item in po.items:
        if item.id == item_id:
            return item
    raise NotFoundError("Purchase order line item not found.", code="purchase_order_item_not_found")


def update_item(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    po_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: PurchaseOrderItemUpdate,
    context: AuditContext,
) -> PurchaseOrder:
    po = _get_po_or_404(db, organization_id=organization_id, po_id=po_id)
    _require_draft(po)
    item = _get_item_or_404(po, item_id)
    data = payload.model_dump(exclude_unset=True)
    changes: dict[str, Any] = {}
    if "description" in data and data["description"] != item.description:
        changes["description"] = {"from": item.description, "to": data["description"]}
        item.description = data["description"]
    if "unit_of_measure" in data and data["unit_of_measure"] != item.unit_of_measure:
        changes["unit_of_measure"] = {"from": item.unit_of_measure, "to": data["unit_of_measure"]}
        item.unit_of_measure = data["unit_of_measure"]
    if "quantity" in data and data["quantity"] != item.quantity:
        changes["quantity"] = {"from": str(item.quantity), "to": str(data["quantity"])}
        item.quantity = data["quantity"]
    if "unit_price" in data and data["unit_price"] != item.unit_price:
        changes["unit_price"] = {"from": str(item.unit_price), "to": str(data["unit_price"])}
        item.unit_price = data["unit_price"]
    if changes:
        new_total = compute_line_total(item.quantity, item.unit_price)
        if new_total != item.line_total:
            changes["line_total"] = {"from": str(item.line_total), "to": str(new_total)}
            item.line_total = new_total
        _recalculate(po)
        audit_service.record(
            db,
            organization_id=organization_id,
            actor_user_id=actor.id,
            action="purchase_order.item_updated",
            entity_type="purchase_order",
            entity_id=po.id,
            description=f"Line item {item.line_number} of purchase order {po.po_number} was updated.",
            metadata={"line_number": item.line_number, "changes": changes},
            context=context,
        )
        db.commit()
        po = _get_po_or_404(db, organization_id=organization_id, po_id=po.id)
    return po


def delete_item(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    po_id: uuid.UUID,
    item_id: uuid.UUID,
    context: AuditContext,
) -> PurchaseOrder:
    po = _get_po_or_404(db, organization_id=organization_id, po_id=po_id)
    _require_draft(po)
    item = _get_item_or_404(po, item_id)
    line_number = item.line_number
    po.items.remove(item)
    _recalculate(po)
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="purchase_order.item_removed",
        entity_type="purchase_order",
        entity_id=po.id,
        description=f"Line item {line_number} was removed from purchase order {po.po_number}.",
        metadata={"line_number": line_number},
        context=context,
    )
    db.commit()
    return _get_po_or_404(db, organization_id=organization_id, po_id=po.id)
