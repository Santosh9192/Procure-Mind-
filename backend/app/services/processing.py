"""Background document processing: extraction, invoice persistence, rule evaluation."""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.db.session import session_scope
from app.llm.ollama_client import get_llm_client
from app.models.document import Document
from app.models.enums import DocumentStatus, InvoiceStatus, MatchStatus
from app.models.invoice import Invoice, InvoiceItem
from app.services import audit_service, extraction_service, matching_service, vendor_service
from app.services.extraction_service import ExtractionError, ExtractionOutcome, to_money
from app.utils.storage import get_storage

logger = logging.getLogger("procuremind.processing")


def _mark_failed(db: Session, *, document_id: uuid.UUID, message: str, code: str) -> Document | None:
    db.rollback()
    document = db.get(Document, document_id)
    if document is None:
        return None
    document.status = DocumentStatus.FAILED
    document.processing_error = message[:2000]
    audit_service.record(
        db,
        organization_id=document.organization_id,
        actor_user_id=document.uploaded_by_user_id,
        action="document.processing_failed",
        entity_type="document",
        entity_id=document.id,
        description=f"Processing of document '{document.original_filename}' failed.",
        metadata={"error_code": code, "error": message[:500]},
        context=None,
    )
    db.commit()
    db.refresh(document)
    return document


def _persist_invoice(db: Session, *, document: Document, outcome: ExtractionOutcome) -> Invoice:
    result = outcome.result
    organization_id = document.organization_id
    vendor, _created = vendor_service.resolve_vendor_for_invoice(
        db,
        organization_id=organization_id,
        vendor_name=result.vendor_name,
        vendor_tax_id=result.vendor_tax_id,
        actor_user_id=document.uploaded_by_user_id,
    )
    invoice = Invoice(
        organization_id=organization_id,
        invoice_number=result.invoice_number.strip()[:64],  # type: ignore[union-attr]
        vendor_id=vendor.id,
        submitted_by_user_id=document.uploaded_by_user_id,
        invoice_date=result.invoice_date,  # type: ignore[arg-type]
        due_date=result.due_date,
        currency=(result.currency or "USD")[:3],
        subtotal=to_money(result.subtotal if result.subtotal is not None else Decimal("0")),
        tax_amount=to_money(result.tax_amount if result.tax_amount is not None else Decimal("0")),
        total_amount=to_money(result.total_amount),  # type: ignore[arg-type]
        status=InvoiceStatus.RECEIVED,
        vendor_name_raw=(result.vendor_name or None) and result.vendor_name[:255],
        vendor_tax_id_raw=(result.vendor_tax_id or None) and result.vendor_tax_id[:64],
        po_number_raw=(result.po_number or None) and result.po_number[:64],
        extraction_method=outcome.extraction.method,
        extraction_confidence=Decimal(str(round(result.confidence, 2))),
        raw_extraction={
            **result.to_dict(),
            "llm_fields_used": outcome.llm_fields_used,
            "text_extraction": {
                "method": outcome.extraction.method,
                "page_count": outcome.extraction.page_count,
                "ocr_pages": outcome.extraction.ocr_pages,
            },
        },
        validation_issues=outcome.issues,
        match_status=MatchStatus.NOT_EVALUATED,
    )
    for index, item in enumerate(result.line_items, start=1):
        invoice.items.append(
            InvoiceItem(
                line_number=index,
                description=item.description[:1000],
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=to_money(item.line_total),  # type: ignore[arg-type]
            )
        )
    db.add(invoice)
    db.flush()
    return invoice


def process_document(db: Session, *, document_id: uuid.UUID, llm_client=None) -> Document:
    """Process one uploaded invoice document. Marks the document failed on extraction errors."""
    document = db.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.", code="document_not_found")
    if document.status == DocumentStatus.PROCESSED:
        return document

    document.status = DocumentStatus.PROCESSING
    document.processing_error = None
    db.commit()

    try:
        data = get_storage().read(document.storage_key)
    except Exception:
        logger.exception(
            "document.storage_read_failed",
            extra={"event": "document.storage_read_failed", "document_id": str(document_id)},
        )
        failed = _mark_failed(
            db,
            document_id=document_id,
            message="The stored file could not be read.",
            code="storage_error",
        )
        return failed  # type: ignore[return-value]

    client = llm_client if llm_client is not None else get_llm_client()
    try:
        outcome = extraction_service.extract_invoice(
            data, mime_type=document.mime_type, llm_client=client
        )
    except ExtractionError as exc:
        logger.info(
            "document.extraction_failed",
            extra={"event": "document.extraction_failed", "document_id": str(document_id), "error_code": exc.code},
        )
        failed = _mark_failed(db, document_id=document_id, message=exc.message, code=exc.code)
        return failed  # type: ignore[return-value]
    except Exception:
        logger.exception(
            "document.extraction_error",
            extra={"event": "document.extraction_error", "document_id": str(document_id)},
        )
        failed = _mark_failed(
            db,
            document_id=document_id,
            message="Unexpected error while extracting text from the document.",
            code="extraction_error",
        )
        return failed  # type: ignore[return-value]

    result = outcome.result
    if not outcome.has_core_fields:
        missing = [
            name.replace("_", " ") for name in ("invoice_number", "total_amount") if getattr(result, name) is None
        ]
        failed = _mark_failed(
            db,
            document_id=document_id,
            message="Required invoice fields could not be extracted (missing " + " and ".join(missing) + ").",
            code="incomplete_extraction",
        )
        return failed  # type: ignore[return-value]

    try:
        invoice = _persist_invoice(db, document=document, outcome=outcome)
        document.status = DocumentStatus.PROCESSED
        document.invoice_id = invoice.id
        document.processing_error = None
        db.flush()
        audit_service.record(
            db,
            organization_id=document.organization_id,
            actor_user_id=document.uploaded_by_user_id,
            action="invoice.processed",
            entity_type="invoice",
            entity_id=invoice.id,
            description=f"Invoice {invoice.invoice_number} was created from document '{document.original_filename}'.",
            metadata={
                "document_id": str(document.id),
                "extraction_method": outcome.extraction.method,
                "llm_fields_used": outcome.llm_fields_used,
                "confidence": float(result.confidence),
                "issue_codes": sorted({item["code"] for item in outcome.issues}),
            },
            context=None,
        )
        evaluation = matching_service.evaluate_invoice(
            db, invoice=invoice, actor_user_id=document.uploaded_by_user_id
        )
        audit_service.record(
            db,
            organization_id=document.organization_id,
            actor_user_id=document.uploaded_by_user_id,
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
            context=None,
        )
        db.commit()
        logger.info(
            "invoice.processed",
            extra={
                "event": "invoice.processed",
                "document_id": str(document.id),
                "invoice_id": str(invoice.id),
                "match_status": str(invoice.match_status),
                "alert_count": len(evaluation.alerts),
                "extraction_method": outcome.extraction.method,
            },
        )
        db.refresh(document)
        return document
    except SQLAlchemyError:
        logger.exception(
            "invoice.persistence_failed",
            extra={"event": "invoice.persistence_failed", "document_id": str(document_id)},
        )
        failed = _mark_failed(
            db,
            document_id=document_id,
            message="The extracted invoice data could not be saved.",
            code="persistence_error",
        )
        return failed  # type: ignore[return-value]


def process_document_in_background(document_id: uuid.UUID) -> None:
    """Entry point for FastAPI BackgroundTasks. Opens its own database session."""
    try:
        with session_scope() as db:
            process_document(db, document_id=document_id)
    except Exception:
        logger.exception(
            "document.background_processing_failed",
            extra={"event": "document.background_processing_failed", "document_id": str(document_id)},
        )
