"""Read-only tools for investigation agents.

Every tool only reads database rows, saved model files or stored knowledge
vectors. No tool writes, deletes, pays, approves or changes a bank account.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable

from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ServiceUnavailableError
from app.models.document import Document
from app.models.enums import AlertStatus, InvoiceStatus
from app.models.invoice import Invoice
from app.models.purchase_order import PurchaseOrder
from app.models.risk_alert import RiskAlert
from app.models.vendor import Vendor
from app.models.vendor_profile_change import VendorProfileChange
from app.services import invoice_service, knowledge_service, matching_service, ml_service, risk_service
from app.services.extraction_service import format_money, to_money
from app.services.vendor_service import normalize_vendor_name
from app.utils.masking import mask_bank_account


def _money(value: Decimal | None) -> str | None:
    return format_money(value) if value is not None else None


def _date(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def get_invoice_details(
    db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID
) -> dict[str, Any]:
    invoice = invoice_service.get_invoice(
        db, organization_id=organization_id, invoice_id=invoice_id
    )
    alerts = risk_service.list_invoice_alerts(
        db, organization_id=organization_id, invoice_id=invoice.id
    )
    vendor = invoice.vendor
    po = invoice.purchase_order
    return {
        "invoice": {
            "id": str(invoice.id),
            "invoice_number": invoice.invoice_number,
            "vendor_id": str(invoice.vendor_id),
            "invoice_date": _date(invoice.invoice_date),
            "due_date": _date(invoice.due_date),
            "currency": invoice.currency,
            "subtotal": _money(invoice.subtotal),
            "tax_amount": _money(invoice.tax_amount),
            "total_amount": _money(invoice.total_amount),
            "status": str(invoice.status),
            "match_status": str(invoice.match_status),
            "purchase_order_id": str(invoice.purchase_order_id) if invoice.purchase_order_id else None,
            "po_number_raw": invoice.po_number_raw,
            "vendor_name_raw": invoice.vendor_name_raw,
            "extraction_confidence": str(invoice.extraction_confidence)
            if invoice.extraction_confidence is not None
            else None,
        },
        "vendor": {
            "id": str(vendor.id),
            "name": vendor.name,
            "code": vendor.code,
            "status": str(vendor.status),
            "tax_id": vendor.tax_id,
            "bank_name": vendor.bank_name,
            "bank_account_masked": mask_bank_account(vendor.bank_account) if vendor.bank_account else None,
            "created_at": vendor.created_at.isoformat() if vendor.created_at else None,
        },
        "purchase_order": (
            {
                "id": str(po.id),
                "po_number": po.po_number,
                "vendor_id": str(po.vendor_id),
                "issue_date": _date(po.issue_date),
                "currency": po.currency,
                "total_amount": _money(po.total_amount),
                "status": str(po.status),
            }
            if po is not None
            else None
        ),
        "line_items": [
            {
                "id": str(item.id),
                "line_number": item.line_number,
                "description": item.description,
                "quantity": str(item.quantity),
                "unit_price": str(item.unit_price),
                "line_total": _money(item.line_total),
                "purchase_order_item_id": str(item.purchase_order_item_id)
                if item.purchase_order_item_id
                else None,
            }
            for item in invoice.items
        ],
        "alerts": [
            {
                "id": str(alert.id),
                "rule_id": alert.rule_id,
                "title": alert.title,
                "category": str(alert.category),
                "severity": str(alert.severity),
                "status": str(alert.status),
                "explanation": alert.description,
                "observed_value": alert.observed_value,
                "expected_value": alert.expected_value,
                "difference": alert.difference,
            }
            for alert in alerts
        ],
        "match_summary": invoice.match_summary,
    }


def get_vendor_history(
    db: Session, *, organization_id: uuid.UUID, vendor_id: uuid.UUID
) -> dict[str, Any]:
    vendor = db.scalar(
        select(Vendor).where(
            Vendor.id == vendor_id, Vendor.organization_id == organization_id
        )
    )
    if vendor is None:
        raise NotFoundError("Vendor not found.", code="vendor_not_found")

    since = datetime.now(timezone.utc).date() - timedelta(days=365)
    totals = db.execute(
        select(
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.total_amount), 0),
        ).where(
            Invoice.organization_id == organization_id,
            Invoice.vendor_id == vendor_id,
            Invoice.invoice_date >= since,
        )
    ).one()
    org_total = db.scalar(
        select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
            Invoice.organization_id == organization_id,
            Invoice.invoice_date >= since,
        )
    )
    recent = list(
        db.scalars(
            select(Invoice)
            .where(
                Invoice.organization_id == organization_id,
                Invoice.vendor_id == vendor_id,
            )
            .order_by(Invoice.invoice_date.desc(), Invoice.created_at.desc())
            .limit(10)
        ).all()
    )
    changes = list(
        db.scalars(
            select(VendorProfileChange)
            .where(
                VendorProfileChange.organization_id == organization_id,
                VendorProfileChange.vendor_id == vendor_id,
            )
            .order_by(VendorProfileChange.created_at.desc())
            .limit(10)
        ).all()
    )
    open_alerts = db.scalar(
        select(func.count()).select_from(RiskAlert).where(
            RiskAlert.organization_id == organization_id,
            RiskAlert.vendor_id == vendor_id,
            RiskAlert.status.in_(
                [AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED, AlertStatus.INVESTIGATING]
            ),
        )
    )
    vendor_total = to_money(Decimal(str(totals[1] or 0)))
    org_total_money = to_money(Decimal(str(org_total or 0)))
    share = (
        round(float(vendor_total / org_total_money * 100), 2)
        if org_total_money > 0
        else 0.0
    )
    first_invoice = db.scalar(
        select(func.min(Invoice.invoice_date)).where(
            Invoice.organization_id == organization_id,
            Invoice.vendor_id == vendor_id,
        )
    )
    return {
        "vendor": {
            "id": str(vendor.id),
            "name": vendor.name,
            "code": vendor.code,
            "status": str(vendor.status),
            "tax_id": vendor.tax_id,
            "bank_name": vendor.bank_name,
            "bank_account_masked": mask_bank_account(vendor.bank_account)
            if vendor.bank_account
            else None,
            "created_at": vendor.created_at.isoformat() if vendor.created_at else None,
            "risk_score": str(vendor.risk_score) if vendor.risk_score is not None else None,
        },
        "invoice_count_12m": int(totals[0] or 0),
        "invoice_total_12m": str(vendor_total),
        "share_of_org_invoices_12m_pct": share,
        "open_alert_count": int(open_alerts or 0),
        "first_invoice_date": _date(first_invoice),
        "recent_invoices": [
            {
                "id": str(invoice.id),
                "invoice_number": invoice.invoice_number,
                "invoice_date": _date(invoice.invoice_date),
                "total_amount": _money(invoice.total_amount),
                "status": str(invoice.status),
                "match_status": str(invoice.match_status),
            }
            for invoice in recent
        ],
        "profile_changes": [
            {
                "id": str(change.id),
                "field": change.field_name,
                "old_value": change.old_value,
                "new_value": change.new_value,
                "source": change.source,
                "changed_at": change.created_at.isoformat() if change.created_at else None,
            }
            for change in changes
        ],
    }


def _resolve_po(db: Session, *, organization_id: uuid.UUID, invoice: Invoice) -> PurchaseOrder | None:
    if invoice.purchase_order_id is not None:
        candidate = db.get(PurchaseOrder, invoice.purchase_order_id)
        if candidate is not None and candidate.organization_id == organization_id:
            return candidate
    if invoice.po_number_raw:
        return db.scalar(
            select(PurchaseOrder)
            .where(
                PurchaseOrder.organization_id == organization_id,
                func.upper(func.trim(PurchaseOrder.po_number))
                == invoice.po_number_raw.strip().upper(),
            )
            .order_by(PurchaseOrder.created_at.desc())
            .limit(1)
        )
    return None


def compare_purchase_order(
    db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID
) -> dict[str, Any]:
    invoice = invoice_service.get_invoice(
        db, organization_id=organization_id, invoice_id=invoice_id
    )
    po = _resolve_po(db, organization_id=organization_id, invoice=invoice)
    if po is None:
        return {
            "status": "unmatched",
            "purchase_order": None,
            "issues": [
                {
                    "code": "missing_purchase_order",
                    "message": (
                        f"The invoice references purchase order {invoice.po_number_raw}."
                        if invoice.po_number_raw
                        else "The invoice does not reference a purchase order."
                    ),
                }
            ],
            "totals": {"invoice_total": _money(invoice.total_amount)},
        }

    po_items = {item.id: item for item in po.items}
    issues: list[dict[str, Any]] = []
    if po.vendor_id != invoice.vendor_id:
        issues.append(
            {
                "code": "vendor_mismatch",
                "purchase_order_item_id": None,
                "message": "The invoice vendor differs from the purchase order vendor.",
            }
        )

    for item in invoice.items:
        po_item = po_items.get(item.purchase_order_item_id) if item.purchase_order_item_id else None
        if po_item is None:
            issues.append(
                {
                    "code": "unmatched_line",
                    "invoice_item_id": str(item.id),
                    "invoice_line": item.line_number,
                    "message": (
                        f"Invoice line {item.line_number} '{item.description}' has no "
                        f"matching line on purchase order {po.po_number}."
                    ),
                }
            )
            continue
        if item.quantity > po_item.quantity:
            issues.append(
                {
                    "code": "quantity_exceeded",
                    "invoice_item_id": str(item.id),
                    "purchase_order_item_id": str(po_item.id),
                    "invoice_line": item.line_number,
                    "message": (
                        f"Invoice line {item.line_number} invoices {item.quantity} units, "
                        f"but the purchase order ordered {po_item.quantity} units."
                    ),
                }
            )
        if po_item.unit_price > 0 and item.unit_price != po_item.unit_price:
            issues.append(
                {
                    "code": "unit_price_variance",
                    "invoice_item_id": str(item.id),
                    "purchase_order_item_id": str(po_item.id),
                    "invoice_line": item.line_number,
                    "message": (
                        f"Invoice line {item.line_number} unit price is {item.unit_price}, "
                        f"but the purchase order price is {po_item.unit_price}."
                    ),
                }
            )

    other_invoiced = to_money(
        Decimal(
            str(
                db.scalar(
                    select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
                        Invoice.organization_id == organization_id,
                        Invoice.purchase_order_id == po.id,
                        Invoice.id != invoice.id,
                        Invoice.status != InvoiceStatus.REJECTED,
                    )
                )
                or 0
            )
        )
    )
    po_total = to_money(po.total_amount)
    invoice_total = to_money(invoice.total_amount)
    remaining = to_money(po_total - other_invoiced)
    excess = to_money(invoice_total - remaining)
    if excess > 0:
        issues.append(
            {
                "code": "amount_exceeded",
                "message": (
                    f"The invoice total {format_money(invoice_total)} is greater than the "
                    f"remaining purchase order amount {format_money(remaining)}."
                ),
            }
        )

    return {
        "status": "mismatched" if issues else "matched",
        "purchase_order": {
            "id": str(po.id),
            "po_number": po.po_number,
            "vendor_id": str(po.vendor_id),
            "issue_date": _date(po.issue_date),
            "total_amount": _money(po_total),
            "status": str(po.status),
        },
        "issues": issues,
        "totals": {
            "invoice_total": _money(invoice_total),
            "purchase_order_total": _money(po_total),
            "other_invoices_total": _money(other_invoiced),
            "remaining_before_invoice": _money(remaining),
            "difference": _money(excess),
        },
    }


def detect_duplicate_invoice(
    db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID
) -> dict[str, Any]:
    invoice = invoice_service.get_invoice(
        db, organization_id=organization_id, invoice_id=invoice_id
    )
    normalized_number = matching_service.normalize_invoice_number(invoice.invoice_number)
    others = list(
        db.scalars(
            select(Invoice).where(
                Invoice.organization_id == organization_id,
                Invoice.vendor_id == invoice.vendor_id,
                Invoice.id != invoice.id,
            )
        ).all()
    )
    duplicates: list[dict[str, Any]] = []
    for other in others:
        other_number = matching_service.normalize_invoice_number(other.invoice_number)
        reason: str | None = None
        if other_number == normalized_number:
            reason = "exact_same_invoice_number"
        else:
            similarity = fuzz.ratio(normalized_number, other_number)
            total = to_money(invoice.total_amount)
            other_total = to_money(other.total_amount)
            close_amount = (
                abs(total - other_total) <= other_total * Decimal("0.01")
                if other_total > 0
                else total == other_total
            )
            if similarity >= 90 and close_amount:
                reason = "similar_invoice_number_and_amount"
        if reason is not None:
            duplicates.append(
                {
                    "invoice_id": str(other.id),
                    "invoice_number": other.invoice_number,
                    "invoice_date": _date(other.invoice_date),
                    "total_amount": _money(other.total_amount),
                    "status": str(other.status),
                    "reason": reason,
                }
            )

    documents = list(
        db.scalars(
            select(Document).where(
                Document.organization_id == organization_id,
                Document.invoice_id == invoice.id,
            )
        ).all()
    )
    for document in documents:
        same = list(
            db.scalars(
                select(Document).where(
                    Document.organization_id == organization_id,
                    Document.checksum_sha256 == document.checksum_sha256,
                    Document.id != document.id,
                    Document.invoice_id.is_not(None),
                )
            ).all()
        )
        for other_document in same:
            if other_document.invoice_id == invoice.id:
                continue
            other_invoice = db.get(Invoice, other_document.invoice_id)
            if other_invoice is None:
                continue
            duplicates.append(
                {
                    "invoice_id": str(other_invoice.id),
                    "invoice_number": other_invoice.invoice_number,
                    "invoice_date": _date(other_invoice.invoice_date),
                    "total_amount": _money(other_invoice.total_amount),
                    "status": str(other_invoice.status),
                    "reason": "same_file_checksum",
                    "document_id": str(other_document.id),
                }
            )
    return {
        "is_duplicate": bool(duplicates),
        "duplicate_count": len(duplicates),
        "duplicates": duplicates[:10],
    }


def get_risk_analysis(
    db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID
) -> dict[str, Any]:
    try:
        score = ml_service.score_invoice(
            db, organization_id=organization_id, invoice_id=invoice_id
        )
    except (NotFoundError, ServiceUnavailableError) as exc:
        return {"available": False, "reason": str(exc)}
    return {
        "available": True,
        "fraud_probability": score["fraud"]["probability"],
        "fraud_threshold": score["fraud"]["threshold"],
        "is_fraud_signal": score["fraud"]["is_fraud"],
        "anomaly_score": score["anomaly"]["score"],
        "anomaly_threshold": score["anomaly"]["threshold"],
        "is_anomaly": score["anomaly"]["is_anomaly"],
        "risk_level": score["risk_level"],
        "top_factors": score["top_factors"],
        "model": score["model"],
        "disclaimer": score["disclaimer"],
    }


def search_procurement_documents(
    db: Session,
    *,
    organization_id: uuid.UUID,
    query: str,
    limit: int = 3,
) -> dict[str, Any]:
    try:
        documents = knowledge_service.search_documents(
            db, organization_id=organization_id, query=query, top_k=limit
        )
    except ServiceUnavailableError as exc:
        return {"query": query, "documents": [], "error": str(exc)}
    return {"query": query, "documents": documents}


ToolHandler = Callable[..., dict[str, Any]]

TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "get_invoice_details": {
        "handler": get_invoice_details,
        "read_only": True,
        "description": "Read one invoice, its vendor, purchase order, lines and alerts.",
    },
    "get_vendor_history": {
        "handler": get_vendor_history,
        "read_only": True,
        "description": "Read vendor profile, invoice history, alerts and profile changes.",
    },
    "compare_purchase_order": {
        "handler": compare_purchase_order,
        "read_only": True,
        "description": "Compare an invoice with its purchase order without writing.",
    },
    "detect_duplicate_invoice": {
        "handler": detect_duplicate_invoice,
        "read_only": True,
        "description": "Find duplicate invoice numbers, amounts and file hashes.",
    },
    "get_risk_analysis": {
        "handler": get_risk_analysis,
        "read_only": True,
        "description": "Read the saved ML fraud and anomaly scores for an invoice.",
    },
    "search_procurement_documents": {
        "handler": search_procurement_documents,
        "read_only": True,
        "description": "Search the organization's indexed procurement documents.",
    },
}
