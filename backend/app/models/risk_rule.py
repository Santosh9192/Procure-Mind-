from __future__ import annotations

from typing import TYPE_CHECKING
import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, UniqueConstraint, Uuid, text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TenantMixin
from app.models.enums import AlertSeverity, str_enum

if TYPE_CHECKING:
    pass


class RiskRuleConfig(TenantMixin, Base):
    """Per-organization override of one risk rule (enabled flag, severity, parameters)."""

    __tablename__ = "risk_rules"

    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa_text("true"))
    severity: Mapped[AlertSeverity | None] = mapped_column(str_enum(AlertSeverity), nullable=True)
    parameters: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "rule_id", name="uq_risk_rules_organization_id_rule_id"),
        CheckConstraint("length(trim(rule_id)) > 0", name="rule_id_not_blank"),
    )
