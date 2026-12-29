"""Invoice upload, listing, search, detail and evaluation endpoints."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.config import get_settings
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import InvoiceStatus, MatchStatus
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.document import DocumentRead
from app.schemas.invoice import InvoiceDetail, InvoiceListResponse, InvoiceRead, InvoiceUploadResponse
from app.services import invoice_service, processing, risk_service
from app.services.audit_service import AuditContext

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


@router.post(
    "/upload",
    response_model=InvoiceUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload an invoice document (PDF, PNG, JPG) for background processing",
    responses={
        **_AUTH_ERRORS,
        400: {"model": ErrorResponse, "description": "Invalid or damaged file"},
        409: {"model": ErrorResponse, "description": "Duplicate file (same SHA-256 hash)"},
        413: {"model": ErrorResponse, "description": "File too large"},
        415: {"model": ErrorResponse, "description": "Unsupported file type"},
    },
)
async def upload_invoice(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="Invoice file: PDF, PNG or JPG"),
    current_user: User = Depends(require_permission(Permission.INVOICES_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> InvoiceUploadResponse:
    settings = get_settings()
    try:
        data = await file.read(settings.max_upload_size_bytes + 1)
    finally:
        await file.close()
    document = invoice_service.upload_document(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        filename=file.filename,
        content_type=file.content_type,
        data=data,
        context=context,
    )
    background_tasks.add_task(processing.process_document_in_background, document.id)
    return InvoiceUploadResponse(document=DocumentRead.model_validate(document))


@router.get(
    "",
    response_model=InvoiceListResponse,
    summary="List, search and filter invoices",
    responses=_AUTH_ERRORS,
)
def list_invoices(
    search: str | None = Query(default=None, max_length=200, description="Matches invoice number, vendor name or PO number"),
    status_filter: InvoiceStatus | None = Query(default=None, alias="status"),
    match_status: MatchStatus | None = Query(default=None),
    vendor_id: uuid.UUID | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    min_total: Decimal | None = Query(default=None, ge=0),
    max_total: Decimal | None = Query(default=None, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.INVOICES_READ)),
    db: Session = Depends(get_db),
) -> InvoiceListResponse:
    invoices, total = invoice_service.list_invoices(
        db,
        organization_id=current_user.organization_id,
        search=search,
        status=status_filter,
        match_status=match_status,
        vendor_id=vendor_id,
        currency=currency,
        date_from=date_from,
        date_to=date_to,
        min_total=min_total,
        max_total=max_total,
        limit=limit,
        offset=offset,
    )
    return InvoiceListResponse(
        items=[InvoiceRead.model_validate(invoice) for invoice in invoices],
        total=total,
        limit=limit,
        offset=offset,
    )


def _detail(db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID) -> InvoiceDetail:
    invoice = invoice_service.get_invoice(db, organization_id=organization_id, invoice_id=invoice_id)
    alerts = risk_service.list_invoice_alerts(db, organization_id=organization_id, invoice_id=invoice.id)
    return InvoiceDetail.from_invoice(invoice, alerts)


@router.get(
    "/{invoice_id}",
    response_model=InvoiceDetail,
    summary="Get invoice detail with line items, extraction data and risk alerts",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Invoice not found"}},
)
def get_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVOICES_READ)),
    db: Session = Depends(get_db),
) -> InvoiceDetail:
    return _detail(db, organization_id=current_user.organization_id, invoice_id=invoice_id)


@router.post(
    "/{invoice_id}/evaluate",
    response_model=InvoiceDetail,
    summary="Re-run PO matching and deterministic risk rules for an invoice",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Invoice not found"}},
)
def evaluate_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVOICES_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> InvoiceDetail:
    invoice_service.evaluate_invoice(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        invoice_id=invoice_id,
        context=context,
    )
    return _detail(db, organization_id=current_user.organization_id, invoice_id=invoice_id)
