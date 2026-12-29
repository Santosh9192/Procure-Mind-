from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TenantMixin
from app.models.enums import ModelRunStatus, ModelRunType, str_enum

if TYPE_CHECKING:
    from app.models.report import Report
    from app.models.risk_alert import RiskAlert


class ModelRun(TenantMixin, Base):
    """Bookkeeping for one execution of an ML model or an LLM task."""

    __tablename__ = "model_runs"

    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    run_type: Mapped[ModelRunType] = mapped_column(str_enum(ModelRunType), nullable=False)
    status: Mapped[ModelRunStatus] = mapped_column(
        str_enum(ModelRunStatus),
        nullable=False,
        default=ModelRunStatus.PENDING,
        server_default=ModelRunStatus.PENDING.value,
    )
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    input_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parameters: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    metrics: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    risk_alerts: Mapped[list["RiskAlert"]] = relationship(back_populates="model_run")
    reports: Mapped[list["Report"]] = relationship(back_populates="model_run")

    __table_args__ = (
        Index("ix_model_runs_organization_id_run_type_status", "organization_id", "run_type", "status"),
        Index("ix_model_runs_organization_id_created_at", "organization_id", "created_at"),
        CheckConstraint("length(trim(model_name)) > 0", name="model_name_not_blank"),
        CheckConstraint("length(trim(model_version)) > 0", name="model_version_not_blank"),
        CheckConstraint("input_count IS NULL OR input_count >= 0", name="input_count_non_negative"),
        CheckConstraint("output_count IS NULL OR output_count >= 0", name="output_count_non_negative"),
    )
