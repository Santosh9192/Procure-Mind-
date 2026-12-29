"""Vendor management, identity resolution and profile change history."""

from __future__ import annotations

import re
import uuid
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.enums import VendorStatus
from app.models.vendor import Vendor
from app.models.vendor_profile_change import VendorProfileChange
from app.schemas.vendor import VendorCreate, VendorUpdate
from app.services import audit_service
from app.services.audit_service import AuditContext
from app.utils.masking import mask_bank_account

TRACKED_FIELDS = (
    "name",
    "tax_id",
    "contact_email",
    "phone",
    "address",
    "country",
    "bank_name",
    "bank_account",
    "status",
)

# Minimum name similarity used when linking an extracted invoice to an existing vendor by name.
AUTO_MATCH_NAME_SIMILARITY = 92


def normalize_tax_id(value: str | None) -> str | None:
    if not value:
        return None
    normalized = re.sub(r"[^A-Za-z0-9]", "", value).upper()
    return normalized or None


def normalize_vendor_name(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _serialize(field_name: str, value: Any) -> str | None:
    if value is None:
        return None
    if field_name == "status":
        return str(value)
    if field_name == "bank_account":
        return mask_bank_account(str(value))
    return str(value)


def _format_change(field_name: str, value: Any) -> str | None:
    return _serialize(field_name, value)


def _get_or_404(db: Session, *, organization_id: uuid.UUID, vendor_id: uuid.UUID) -> Vendor:
    vendor = db.scalar(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.organization_id == organization_id)
    )
    if vendor is None:
        raise NotFoundError("Vendor not found.", code="vendor_not_found")
    return vendor


def list_vendors(
    db: Session,
    *,
    organization_id: uuid.UUID,
    search: str | None = None,
    status: VendorStatus | None = None,
    limit: int,
    offset: int,
) -> tuple[list[Vendor], int]:
    filters = [Vendor.organization_id == organization_id]
    if status is not None:
        filters.append(Vendor.status == status)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Vendor.name.ilike(term),
                Vendor.code.ilike(term),
                Vendor.tax_id.ilike(term),
                Vendor.contact_email.ilike(term),
            )
        )
    total = db.scalar(select(func.count()).select_from(Vendor).where(*filters))
    rows = db.scalars(
        select(Vendor).where(*filters).order_by(Vendor.name, Vendor.id).limit(limit).offset(offset)
    ).all()
    return list(rows), int(total or 0)


def get_vendor(db: Session, *, organization_id: uuid.UUID, vendor_id: uuid.UUID) -> Vendor:
    return _get_or_404(db, organization_id=organization_id, vendor_id=vendor_id)


def create_vendor(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    payload: VendorCreate,
    context: AuditContext,
) -> Vendor:
    code_exists = db.scalar(
        select(Vendor.id).where(
            Vendor.organization_id == organization_id, Vendor.code == payload.code
        )
    )
    if code_exists is not None:
        raise ConflictError("A vendor with this code already exists.", code="vendor_code_exists")

    vendor = Vendor(
        organization_id=organization_id,
        name=payload.name,
        code=payload.code,
        tax_id=payload.tax_id,
        tax_id_normalized=normalize_tax_id(payload.tax_id),
        contact_email=str(payload.contact_email) if payload.contact_email else None,
        phone=payload.phone,
        address=payload.address,
        country=payload.country.upper() if payload.country else None,
        bank_name=payload.bank_name,
        bank_account=payload.bank_account,
        status=payload.status,
    )
    db.add(vendor)
    db.flush()
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="vendor.created",
        entity_type="vendor",
        entity_id=vendor.id,
        description=f"Vendor {vendor.name} was created.",
        metadata={"code": vendor.code, "name": vendor.name},
        context=context,
    )
    db.commit()
    db.refresh(vendor)
    return vendor


def update_vendor(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    vendor_id: uuid.UUID,
    payload: VendorUpdate,
    context: AuditContext,
) -> Vendor:
    vendor = _get_or_404(db, organization_id=organization_id, vendor_id=vendor_id)
    data = payload.model_dump(exclude_unset=True)
    changes: dict[str, Any] = {}
    history: list[VendorProfileChange] = []

    for field_name in TRACKED_FIELDS:
        if field_name not in data:
            continue
        new_value = data[field_name]
        old_value = getattr(vendor, field_name)
        if field_name == "status":
            new_value = VendorStatus(new_value)
        if field_name == "country" and new_value:
            new_value = new_value.upper()
        if _serialize(field_name, old_value) == _serialize(field_name, new_value):
            continue
        setattr(vendor, field_name, new_value)
        if field_name == "tax_id":
            vendor.tax_id_normalized = normalize_tax_id(new_value)
        changes[field_name] = {
            "from": _format_change(field_name, old_value),
            "to": _format_change(field_name, new_value),
        }
        history.append(
            VendorProfileChange(
                organization_id=organization_id,
                vendor_id=vendor.id,
                field_name=field_name,
                old_value=_format_change(field_name, old_value),
                new_value=_format_change(field_name, new_value),
                source="manual",
                changed_by_user_id=actor.id,
            )
        )

    if changes:
        db.add_all(history)
        audit_service.record(
            db,
            organization_id=organization_id,
            actor_user_id=actor.id,
            action="vendor.updated",
            entity_type="vendor",
            entity_id=vendor.id,
            description=f"Vendor {vendor.name} was updated.",
            metadata={"changes": changes},
            context=context,
        )
        db.commit()
        db.refresh(vendor)
    return vendor


def list_profile_changes(
    db: Session,
    *,
    organization_id: uuid.UUID,
    vendor_id: uuid.UUID,
    limit: int,
    offset: int,
) -> tuple[list[VendorProfileChange], int]:
    _get_or_404(db, organization_id=organization_id, vendor_id=vendor_id)
    filters = [
        VendorProfileChange.organization_id == organization_id,
        VendorProfileChange.vendor_id == vendor_id,
    ]
    total = db.scalar(select(func.count()).select_from(VendorProfileChange).where(*filters))
    rows = db.scalars(
        select(VendorProfileChange)
        .where(*filters)
        .order_by(VendorProfileChange.created_at.desc(), VendorProfileChange.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total or 0)


def _generate_vendor_code(db: Session, organization_id: uuid.UUID) -> str:
    codes = db.scalars(
        select(Vendor.code).where(
            Vendor.organization_id == organization_id, Vendor.code.like("V-%")
        )
    ).all()
    highest = 0
    for code in codes:
        match = re.fullmatch(r"V-(\d+)", code)
        if match:
            highest = max(highest, int(match.group(1)))
    candidate = f"V-{highest + 1:04d}"
    while db.scalar(
        select(Vendor.id).where(
            Vendor.organization_id == organization_id, Vendor.code == candidate
        )
    ):
        highest += 1
        candidate = f"V-{highest + 1:04d}"
    return candidate


def resolve_vendor_for_invoice(
    db: Session,
    *,
    organization_id: uuid.UUID,
    vendor_name: str | None,
    vendor_tax_id: str | None,
    actor_user_id: uuid.UUID | None = None,
) -> tuple[Vendor, bool]:
    """Find the vendor for an extracted invoice, or create it as pending review.

    Order: normalized tax ID match first (strong identity), then high-similarity name match.
    Returns ``(vendor, created)``.
    """
    normalized_tax_id = normalize_tax_id(vendor_tax_id)
    if normalized_tax_id:
        by_tax = db.scalar(
            select(Vendor)
            .where(
                Vendor.organization_id == organization_id,
                Vendor.tax_id_normalized == normalized_tax_id,
            )
            .order_by(Vendor.created_at, Vendor.id)
            .limit(1)
        )
        if by_tax is not None:
            return by_tax, False

    display_name = (vendor_name or "").strip()[:255] or "Unknown Vendor"
    normalized_name = normalize_vendor_name(display_name)
    if normalized_name:
        vendors = db.scalars(
            select(Vendor).where(Vendor.organization_id == organization_id)
        ).all()
        best: Vendor | None = None
        best_score = 0.0
        for candidate in vendors:
            candidate_name = normalize_vendor_name(candidate.name)
            if not candidate_name:
                continue
            if candidate_name == normalized_name:
                return candidate, False
            score = fuzz.token_set_ratio(normalized_name, candidate_name)
            if score > best_score:
                best, best_score = candidate, score
        if best is not None and best_score >= AUTO_MATCH_NAME_SIMILARITY:
            return best, False

    vendor = Vendor(
        organization_id=organization_id,
        name=display_name,
        code=_generate_vendor_code(db, organization_id),
        tax_id=(vendor_tax_id or None),
        tax_id_normalized=normalized_tax_id,
        status=VendorStatus.PENDING_REVIEW,
    )
    db.add(vendor)
    db.flush()
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="vendor.auto_created",
        entity_type="vendor",
        entity_id=vendor.id,
        description=f"Vendor {vendor.name} was created from an uploaded invoice.",
        metadata={"code": vendor.code, "name": vendor.name, "tax_id": vendor.tax_id},
        context=None,
    )
    return vendor, True
