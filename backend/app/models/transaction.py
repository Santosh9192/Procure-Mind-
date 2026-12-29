from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TenantMixin
from app.models.enums import TransactionStatus, TransactionType, str_enum

if TYPE_CHECKING:
    from app.models.invoice import Invoice
    from app.models.risk_alert import RiskAlert
    from app.models.vendor import Vendor


class Transaction(TenantMixin, Base):
    """A payment, refund or adjustment related to an invoice or a vendor."""

    __tablename__ = "transactions"

    transaction_reference: Mapped[str] = mapped_column(String(100), nullable=False)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True, index=True
    )
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    transaction_type: Mapped[TransactionType] = mapped_column(
        str_enum(TransactionType), nullable=False, default=TransactionType.PAYMENT
    )
    payment_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TransactionStatus] = mapped_column(
        str_enum(TransactionStatus),
        nullable=False,
        default=TransactionStatus.PENDING,
        server_default=TransactionStatus.PENDING.value,
    )

    invoice: Mapped["Invoice | None"] = relationship(back_populates="transactions")
    vendor: Mapped["Vendor | None"] = relationship(back_populates="transactions")
    risk_alerts: Mapped[list["RiskAlert"]] = relationship(back_populates="transaction")

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "transaction_reference", name="uq_transactions_organization_id_transaction_reference"
        ),
        Index("ix_transactions_organization_id_transaction_date", "organization_id", "transaction_date"),
        Index("ix_transactions_organization_id_vendor_id", "organization_id", "vendor_id"),
        CheckConstraint("length(trim(transaction_reference)) > 0", name="reference_not_blank"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )
