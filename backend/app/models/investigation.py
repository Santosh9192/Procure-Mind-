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
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import text as sa_text

from app.db.base import Base
from app.db.mixins import TenantMixin
from app.models.enums import (
    EvidenceType,
    InvestigationRunStatus,
    InvestigationStatus,
    InvestigationStepStatus,
    Priority,
    str_enum,
)

if TYPE_CHECKING:
    from app.models.document import Document, DocumentChunk
    from app.models.report import Report
    from app.models.risk_alert import RiskAlert


class Investigation(TenantMixin, Base):
    __tablename__ = "investigations"

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[InvestigationStatus] = mapped_column(
        str_enum(InvestigationStatus),
        nullable=False,
        default=InvestigationStatus.OPEN,
        server_default=InvestigationStatus.OPEN.value,
    )
    priority: Mapped[Priority] = mapped_column(
        str_enum(Priority),
        nullable=False,
        default=Priority.MEDIUM,
        server_default=Priority.MEDIUM.value,
    )
    risk_alert_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("risk_alerts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    conclusion: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    risk_alert: Mapped["RiskAlert | None"] = relationship()
    evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan", passive_deletes=True
    )
    reports: Mapped[list["Report"]] = relationship(back_populates="investigation")
    runs: Mapped[list["InvestigationRun"]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        Index("ix_investigations_organization_id_status", "organization_id", "status"),
        Index("ix_investigations_organization_id_priority", "organization_id", "priority"),
        Index("ix_investigations_organization_id_created_at", "organization_id", "created_at"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
    )


class Evidence(TenantMixin, Base):
    """A cited item that supports an investigation finding."""

    __tablename__ = "evidence"

    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True
    )
    evidence_type: Mapped[EvidenceType] = mapped_column(
        str_enum(EvidenceType), nullable=False, default=EvidenceType.NOTE
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Location inside the source, for example {"page": 2, "start_char": 100}.
    locator: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    collected_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    investigation: Mapped["Investigation"] = relationship(back_populates="evidence")
    document: Mapped["Document | None"] = relationship(back_populates="evidence")
    chunk: Mapped["DocumentChunk | None"] = relationship(back_populates="evidence")

    __table_args__ = (
        Index("ix_evidence_organization_id_investigation_id", "organization_id", "investigation_id"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
    )


class InvestigationRun(TenantMixin, Base):
    """One execution of the investigation workflow, with its persisted graph state."""

    __tablename__ = "investigation_runs"

    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[InvestigationRunStatus] = mapped_column(
        str_enum(InvestigationRunStatus),
        nullable=False,
        default=InvestigationRunStatus.PENDING,
        server_default=InvestigationRunStatus.PENDING.value,
    )
    current_step: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    investigation: Mapped["Investigation"] = relationship(back_populates="runs")
    steps: Mapped[list["InvestigationStep"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InvestigationStep.sequence",
    )

    __table_args__ = (
        Index("ix_investigation_runs_organization_id_status", "organization_id", "status"),
        Index("ix_investigation_runs_investigation_id_created_at", "investigation_id", "created_at"),
    )


class InvestigationStep(TenantMixin, Base):
    """One agent execution inside a run, including every read-only tool call."""

    __tablename__ = "investigation_steps"

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigation_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    agent: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[InvestigationStepStatus] = mapped_column(
        str_enum(InvestigationStepStatus),
        nullable=False,
        default=InvestigationStepStatus.COMPLETED,
        server_default=InvestigationStepStatus.COMPLETED.value,
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_calls: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
    output: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=sa_text("0")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    run: Mapped["InvestigationRun"] = relationship(back_populates="steps")

    __table_args__ = (
        UniqueConstraint("run_id", "sequence", name="uq_investigation_steps_run_id_sequence"),
        Index("ix_investigation_steps_investigation_id_sequence", "investigation_id", "sequence"),
        CheckConstraint("sequence > 0", name="sequence_positive"),
        CheckConstraint("duration_ms >= 0", name="duration_non_negative"),
    )
