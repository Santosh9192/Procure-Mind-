from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TenantMixin
from app.models.enums import VendorStatus, str_enum

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.invoice import Invoice
    from app.models.purchase_order import PurchaseOrder
    from app.models.risk_alert import RiskAlert
    from app.models.transaction import Transaction
    from app.models.vendor_profile_change import VendorProfileChange


class Vendor(TenantMixin, Base):
    __tablename__ = "vendors"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    tax_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Upper-case alphanumeric form of tax_id, used for deterministic identity checks.
    tax_id_normalized: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bank_account: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[VendorStatus] = mapped_column(
        str_enum(VendorStatus),
        nullable=False,
        default=VendorStatus.PENDING_REVIEW,
        server_default=VendorStatus.PENDING_REVIEW.value,
    )
    risk_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(back_populates="vendor")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="vendor")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="vendor")
    risk_alerts: Mapped[list["RiskAlert"]] = relationship(back_populates="vendor")
    documents: Mapped[list["Document"]] = relationship(back_populates="vendor")
    profile_changes: Mapped[list["VendorProfileChange"]] = relationship(
        back_populates="vendor", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_vendors_organization_id_code"),
        Index("ix_vendors_organization_id_name", "organization_id", "name"),
        Index("ix_vendors_organization_id_tax_id_normalized", "organization_id", "tax_id_normalized"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("length(trim(code)) > 0", name="code_not_blank"),
        CheckConstraint(
            "risk_score IS NULL OR (risk_score >= 0 AND risk_score <= 100)",
            name="risk_score_range",
        ),
    )
