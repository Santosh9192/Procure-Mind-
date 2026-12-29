from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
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
from app.db.mixins import TenantMixin
from app.models.enums import AlertCategory, AlertSeverity, AlertStatus, str_enum

if TYPE_CHECKING:
    from app.models.invoice import Invoice
    from app.models.model_run import ModelRun
    from app.models.transaction import Transaction
    from app.models.vendor import Vendor


class RiskAlert(TenantMixin, Base):
    """A potential issue raised by rules or ML models. Never a final verdict."""

    __tablename__ = "risk_alerts"

    # Stable identifier of the deterministic rule that produced this alert.
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[AlertCategory] = mapped_column(
        str_enum(AlertCategory), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    difference: Mapped[str | None] = mapped_column(Text, nullable=True)
    # List of evidence references: {"type", "id", "label", "field", "value"}
    evidence: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
    # Deterministic hash used to keep re-evaluation idempotent.
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[AlertSeverity] = mapped_column(
        str_enum(AlertSeverity), nullable=False, default=AlertSeverity.MEDIUM
    )
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    status: Mapped[AlertStatus] = mapped_column(
        str_enum(AlertStatus),
        nullable=False,
        default=AlertStatus.OPEN,
        server_default=AlertStatus.OPEN.value,
    )

    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=True, index=True
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("vendors.id", ondelete="CASCADE"), nullable=True, index=True
    )
    model_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("model_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    invoice: Mapped["Invoice | None"] = relationship(back_populates="risk_alerts")
    transaction: Mapped["Transaction | None"] = relationship(back_populates="risk_alerts")
    vendor: Mapped["Vendor | None"] = relationship(back_populates="risk_alerts")
    model_run: Mapped["ModelRun | None"] = relationship(back_populates="risk_alerts")

    __table_args__ = (
        UniqueConstraint("organization_id", "fingerprint", name="uq_risk_alerts_organization_id_fingerprint"),
        Index("ix_risk_alerts_organization_id_status", "organization_id", "status"),
        Index("ix_risk_alerts_organization_id_severity", "organization_id", "severity"),
        Index("ix_risk_alerts_organization_id_rule_id", "organization_id", "rule_id"),
        Index("ix_risk_alerts_organization_id_category", "organization_id", "category"),
        Index("ix_risk_alerts_organization_id_created_at", "organization_id", "created_at"),
        CheckConstraint("length(trim(rule_id)) > 0", name="rule_id_not_blank"),
        CheckConstraint("length(trim(alert_type)) > 0", name="alert_type_not_blank"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
        CheckConstraint(
            "invoice_id IS NOT NULL OR transaction_id IS NOT NULL OR vendor_id IS NOT NULL",
            name="has_subject",
        ),
    )
