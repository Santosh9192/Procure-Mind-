from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import InvoiceStatus, MatchStatus
from app.schemas.document import DocumentRead
from app.schemas.risk import RiskAlertRead
from app.schemas.vendor import VendorRead


class InvoiceItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    line_number: int
    description: str
    unit_of_measure: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal
    purchase_order_item_id: uuid.UUID | None


class InvoiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    invoice_number: str
    status: InvoiceStatus
    match_status: MatchStatus
    vendor_id: uuid.UUID
    vendor: VendorRead
    purchase_order_id: uuid.UUID | None
    po_number_raw: str | None
    vendor_name_raw: str | None
    vendor_tax_id_raw: str | None
    invoice_date: date
    due_date: date | None
    currency: str
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    extraction_method: str | None
    extraction_confidence: Decimal | None
    matched_at: datetime | None
    created_at: datetime
    updated_at: datetime


class InvoiceDetail(InvoiceRead):
    submitted_by_user_id: uuid.UUID | None
    items: list[InvoiceItemRead]
    document: DocumentRead | None
    alerts: list[RiskAlertRead]
    raw_extraction: dict[str, Any]
    validation_issues: list[dict[str, Any]]
    match_summary: dict[str, Any]

    @classmethod
    def from_invoice(cls, invoice: Any, alerts: list[Any]) -> "InvoiceDetail":
        base = InvoiceRead.model_validate(invoice).model_dump()
        document = invoice.documents[0] if invoice.documents else None
        return cls(
            **base,
            submitted_by_user_id=invoice.submitted_by_user_id,
            items=[InvoiceItemRead.model_validate(item) for item in invoice.items],
            document=DocumentRead.model_validate(document) if document is not None else None,
            alerts=[RiskAlertRead.model_validate(alert) for alert in alerts],
            raw_extraction=invoice.raw_extraction or {},
            validation_issues=invoice.validation_issues or [],
            match_summary=invoice.match_summary or {},
        )


class InvoiceListResponse(BaseModel):
    items: list[InvoiceRead]
    total: int
    limit: int
    offset: int


class InvoiceUploadResponse(BaseModel):
    document: DocumentRead
