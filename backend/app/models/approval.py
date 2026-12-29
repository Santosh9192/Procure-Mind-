from __future__ import annotations

from datetime import datetime
import uuid

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TenantMixin
from app.models.enums import ApprovalEntityType, ApprovalStatus, str_enum


class Approval(TenantMixin, Base):
    """A human decision request for a consequential business action."""

    __tablename__ = "approvals"

    entity_type: Mapped[ApprovalEntityType] = mapped_column(
        str_enum(ApprovalEntityType), nullable=False
    )
    # Polymorphic reference: points at the row described by entity_type.
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[ApprovalStatus] = mapped_column(
        str_enum(ApprovalStatus),
        nullable=False,
        default=ApprovalStatus.PENDING,
        server_default=ApprovalStatus.PENDING.value,
    )
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_approvals_organization_id_entity_type_entity_id", "organization_id", "entity_type", "entity_id"),
        Index("ix_approvals_organization_id_status", "organization_id", "status"),
        CheckConstraint(
            "status NOT IN ('approved', 'rejected') OR (decided_by_user_id IS NOT NULL AND decided_at IS NOT NULL)",
            name="decision_fields_required",
        ),
    )
