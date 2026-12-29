from __future__ import annotations

from typing import TYPE_CHECKING
import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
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
from app.models.enums import DocumentStatus, DocumentType, str_enum

if TYPE_CHECKING:
    from app.models.investigation import Evidence
    from app.models.invoice import Invoice
    from app.models.purchase_order import PurchaseOrder
    from app.models.vendor import Vendor


class Document(TenantMixin, Base):
    """An uploaded file. The binary lives in storage, not in the database."""

    __tablename__ = "documents"

    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True, index=True
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_type: Mapped[DocumentType] = mapped_column(
        str_enum(DocumentType), nullable=False, default=DocumentType.OTHER
    )
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[DocumentStatus] = mapped_column(
        str_enum(DocumentStatus),
        nullable=False,
        default=DocumentStatus.UPLOADED,
        server_default=DocumentStatus.UPLOADED.value,
    )
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    doc_metadata: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )

    invoice: Mapped["Invoice | None"] = relationship(back_populates="documents")
    purchase_order: Mapped["PurchaseOrder | None"] = relationship()
    vendor: Mapped["Vendor | None"] = relationship(back_populates="documents")
    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DocumentChunk.chunk_index",
    )
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="document")

    __table_args__ = (
        Index("ix_documents_organization_id_doc_type", "organization_id", "doc_type"),
        Index("ix_documents_organization_id_status", "organization_id", "status"),
        Index("ix_documents_organization_id_checksum_sha256", "organization_id", "checksum_sha256"),
        Index("ix_documents_organization_id_created_at", "organization_id", "created_at"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("size_bytes IS NULL OR size_bytes >= 0", name="size_non_negative"),
        CheckConstraint("length(checksum_sha256) = 64", name="checksum_length"),
    )


class DocumentChunk(TenantMixin, Base):
    """A text chunk of a document. Its vector lives in ChromaDB, keyed by embedding_id."""

    __tablename__ = "document_chunks"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding_collection: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedding_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    chunk_metadata: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )

    document: Mapped["Document"] = relationship(back_populates="chunks")
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="chunk")

    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_document_chunks_document_id_chunk_index"),
        Index("ix_document_chunks_organization_id_document_id", "organization_id", "document_id"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_non_negative"),
        CheckConstraint("token_count IS NULL OR token_count >= 0", name="token_count_non_negative"),
    )
