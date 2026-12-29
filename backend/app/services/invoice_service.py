"""Invoice upload, listing, search, detail and re-evaluation."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models.document import Document
from app.models.enums import DocumentStatus, DocumentType, InvoiceStatus, MatchStatus
from app.models.invoice import Invoice
from app.models.vendor import Vendor
from app.services import audit_service, matching_service, risk_service
from app.services.audit_service import AuditContext
from app.services.risk_service import InvoiceEvaluation
from app.utils.file_validation import sanitize_filename, validate_upload_file
from app.utils.hashing import sha256_bytes
from app.utils.storage import get_storage


def list_invoices(
    db: Session,
    *,
    organization_id: uuid.UUID,
    search: str | None = None,
    status: InvoiceStatus | None = None,
    match_status: MatchStatus | None = None,
    vendor_id: uuid.UUID | None = None,
    currency: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_total: Decimal | None = None,
    max_total: Decimal | None = None,
    limit: int,
    offset: int,
) -> tuple[list[Invoice], int]:
    filters = [Invoice.organization_id == organization_id]
    if status is not None:
        filters.append(Invoice.status == status)
    if match_status is not None:
        filters.append(Invoice.match_status == match_status)
    if vendor_id is not None:
        filters.append(Invoice.vendor_id == vendor_id)
    if currency:
        filters.append(func.upper(Invoice.currency) == currency.strip().upper())
    if date_from is not None:
        filters.append(Invoice.invoice_date >= date_from)
    if date_to is not None:
        filters.append(Invoice.invoice_date <= date_to)
    if min_total is not None:
        filters.append(Invoice.total_amount >= min_total)
    if max_total is not None:
        filters.append(Invoice.total_amount <= max_total)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                Invoice.invoice_number.ilike(term),
                Invoice.vendor_name_raw.ilike(term),
                Invoice.po_number_raw.ilike(term),
                Vendor.name.ilike(term),
            )
        )
    base = select(Invoice).join(Vendor, Invoice.vendor_id == Vendor.id).where(*filters)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(
        base.options(joinedload(Invoice.vendor))
        .order_by(Invoice.invoice_date.desc(), Invoice.created_at.desc(), Invoice.id)
        .limit(limit)
        .offset(offset)
    ).unique().all()
    return list(rows), int(total or 0)


def _invoice_query():
    return select(Invoice).options(
        joinedload(Invoice.vendor),
        selectinload(Invoice.items),
        selectinload(Invoice.documents),
    )


def get_invoice(db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID) -> Invoice:
    invoice = db.scalar(
        _invoice_query()
        .where(Invoice.id == invoice_id, Invoice.organization_id == organization_id)
        .execution_options(populate_existing=True)
    )
    if invoice is None:
        raise NotFoundError("Invoice not found.", code="invoice_not_found")
    return invoice


def upload_document(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    context: AuditContext,
) -> Document:
    settings = get_settings()
    validated = validate_upload_file(
        filename=filename,
        declared_content_type=content_type,
        data=data,
        max_size_bytes=settings.max_upload_size_bytes,
        max_pdf_pages=settings.max_pdf_pages,
    )
    checksum = sha256_bytes(data)
    existing = db.scalar(
        select(Document)
        .where(Document.organization_id == organization_id, Document.checksum_sha256 == checksum)
        .order_by(Document.created_at)
        .limit(1)
    )
    if existing is not None:
        raise ConflictError(
            "This file has already been uploaded to your organization.",
            code="duplicate_document",
            details={
                "existing_document_id": str(existing.id),
                "existing_invoice_id": str(existing.invoice_id) if existing.invoice_id else None,
                "checksum_sha256": checksum,
            },
        )

    document_id = uuid.uuid4()
    storage = get_storage()
    storage_key = storage.save(
        organization_id=organization_id,
        document_id=document_id,
        extension=validated.extension,
        data=data,
    )
    safe_name = sanitize_filename(filename or "document")
    document = Document(
        id=document_id,
        organization_id=organization_id,
        uploaded_by_user_id=actor.id,
        title=safe_name,
        doc_type=DocumentType.INVOICE,
        original_filename=safe_name,
        mime_type=validated.mime_type,
        storage_key=storage_key,
        checksum_sha256=checksum,
        size_bytes=validated.size_bytes,
        status=DocumentStatus.UPLOADED,
        page_count=validated.page_count,
    )
    db.add(document)
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="document.uploaded",
        entity_type="document",
        entity_id=document.id,
        description=f"Invoice document '{safe_name}' was uploaded.",
        metadata={
            "filename": safe_name,
            "mime_type": validated.mime_type,
            "size_bytes": validated.size_bytes,
            "checksum_sha256": checksum,
        },
        context=context,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        storage.delete(storage_key)
        raise ConflictError(
            "This file has already been uploaded to your organization.", code="duplicate_document"
        ) from exc
    except Exception:
        db.rollback()
        storage.delete(storage_key)
        raise
    db.refresh(document)
    return document


def evaluate_invoice(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    invoice_id: uuid.UUID,
    context: AuditContext,
) -> InvoiceEvaluation:
    invoice = get_invoice(db, organization_id=organization_id, invoice_id=invoice_id)
    evaluation = matching_service.evaluate_invoice(db, invoice=invoice, actor_user_id=actor.id)
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="invoice.evaluated",
        entity_type="invoice",
        entity_id=invoice.id,
        description=f"Invoice {invoice.invoice_number} was evaluated against procurement rules.",
        metadata={
            "match_status": str(invoice.match_status),
            "invoice_status": str(invoice.status),
            "alert_count": len(evaluation.alerts),
            "rules_triggered": evaluation.rules_triggered,
        },
        context=context,
    )
    db.commit()
    db.refresh(invoice)
    return evaluation


def get_invoice_alerts(db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID):
    return risk_service.list_invoice_alerts(db, organization_id=organization_id, invoice_id=invoice_id)
