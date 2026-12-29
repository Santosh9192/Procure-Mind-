from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, TenantMixin, UUIDPrimaryKeyMixin
from app.models.enums import InvoiceStatus, MatchStatus, str_enum

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.purchase_order import PurchaseOrder
    from app.models.risk_alert import RiskAlert
    from app.models.transaction import Transaction
    from app.models.vendor import Vendor


class Invoice(TenantMixin, Base):
    __tablename__ = "invoices"

    invoice_number: Mapped[str] = mapped_column(String(64), nullable=False)
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True, index=True
    )
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    status: Mapped[InvoiceStatus] = mapped_column(
        str_enum(InvoiceStatus),
        nullable=False,
        default=InvoiceStatus.RECEIVED,
        server_default=InvoiceStatus.RECEIVED.value,
    )

    # Extraction and matching data. Original values stay in raw_extraction.
    vendor_name_raw: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vendor_tax_id_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    po_number_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extraction_method: Mapped[str | None] = mapped_column(String(32), nullable=True)
    extraction_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    raw_extraction: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    validation_issues: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
    match_status: Mapped[MatchStatus] = mapped_column(
        str_enum(MatchStatus),
        nullable=False,
        default=MatchStatus.NOT_EVALUATED,
        server_default=MatchStatus.NOT_EVALUATED.value,
    )
    match_summary: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    vendor: Mapped["Vendor"] = relationship(back_populates="invoices")
    purchase_order: Mapped["PurchaseOrder | None"] = relationship(back_populates="invoices")
    items: Mapped[list["InvoiceItem"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InvoiceItem.line_number",
    )
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="invoice")
    risk_alerts: Mapped[list["RiskAlert"]] = relationship(back_populates="invoice")
    documents: Mapped[list["Document"]] = relationship(back_populates="invoice")

    __table_args__ = (
        # Not unique on purpose: duplicate invoice numbers are stored and flagged by risk rules.
        Index("ix_invoices_organization_id_invoice_number", "organization_id", "invoice_number"),
        Index("ix_invoices_organization_id_invoice_date", "organization_id", "invoice_date"),
        Index("ix_invoices_organization_id_vendor_id", "organization_id", "vendor_id"),
        Index(
            "ix_invoices_organization_id_vendor_id_invoice_date",
            "organization_id",
            "vendor_id",
            "invoice_date",
        ),
        CheckConstraint("length(trim(invoice_number)) > 0", name="invoice_number_not_blank"),
        CheckConstraint("subtotal >= 0", name="subtotal_non_negative"),
        CheckConstraint("tax_amount >= 0", name="tax_amount_non_negative"),
        CheckConstraint("total_amount >= 0", name="total_amount_non_negative"),
        CheckConstraint("due_date IS NULL OR due_date >= invoice_date", name="due_date_after_invoice_date"),
    )


class InvoiceItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "invoice_items"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("purchase_order_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(20), nullable=False, default="unit")
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    invoice: Mapped["Invoice"] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("invoice_id", "line_number", name="uq_invoice_items_invoice_id_line_number"),
        CheckConstraint("line_number > 0", name="line_number_positive"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
        CheckConstraint("line_total >= 0", name="line_total_non_negative"),
    )
