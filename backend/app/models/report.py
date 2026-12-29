from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TenantMixin
from app.models.enums import ReportStatus, ReportType, str_enum

if TYPE_CHECKING:
    from app.models.investigation import Investigation
    from app.models.model_run import ModelRun


class Report(TenantMixin, Base):
    __tablename__ = "reports"

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    report_type: Mapped[ReportType] = mapped_column(str_enum(ReportType), nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        str_enum(ReportStatus),
        nullable=False,
        default=ReportStatus.DRAFT,
        server_default=ReportStatus.DRAFT.value,
    )
    investigation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("investigations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    model_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("model_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)

    investigation: Mapped["Investigation | None"] = relationship(back_populates="reports")
    model_run: Mapped["ModelRun | None"] = relationship(back_populates="reports")

    __table_args__ = (
        Index("ix_reports_organization_id_status", "organization_id", "status"),
        Index("ix_reports_organization_id_report_type", "organization_id", "report_type"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
    )
