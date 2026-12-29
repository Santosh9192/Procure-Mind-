from __future__ import annotations

from typing import TYPE_CHECKING
import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TenantMixin

if TYPE_CHECKING:
    from app.models.vendor import Vendor


class VendorProfileChange(TenantMixin, Base):
    """History of changes to vendor master data (for profile change detection)."""

    __tablename__ = "vendor_profile_changes"

    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="manual", server_default="manual")
    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    vendor: Mapped["Vendor"] = relationship(back_populates="profile_changes")

    __table_args__ = (
        Index("ix_vendor_profile_changes_organization_id_vendor_id_created_at", "organization_id", "vendor_id", "created_at"),
        CheckConstraint("length(trim(field_name)) > 0", name="field_name_not_blank"),
    )
