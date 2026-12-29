"""Procurement knowledge documents and their text chunks (Phase 5 RAG)."""

from __future__ import annotations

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
from app.models.enums import KnowledgeCategory, KnowledgeStatus, str_enum


class KnowledgeDocument(TenantMixin, Base):
    """An uploaded procurement knowledge document (policy, contract, SOP, guideline)."""

    __tablename__ = "knowledge_documents"

    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[KnowledgeCategory] = mapped_column(
        str_enum(KnowledgeCategory), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=sa_text("0")
    )
    status: Mapped[KnowledgeStatus] = mapped_column(
        str_enum(KnowledgeStatus),
        nullable=False,
        default=KnowledgeStatus.PROCESSING,
        server_default=KnowledgeStatus.PROCESSING.value,
    )
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    doc_metadata: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )

    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="KnowledgeChunk.chunk_index",
    )

    __table_args__ = (
        Index("ix_knowledge_documents_organization_id_category", "organization_id", "category"),
        Index("ix_knowledge_documents_organization_id_status", "organization_id", "status"),
        UniqueConstraint(
            "organization_id", "checksum_sha256", name="uq_knowledge_documents_organization_id_checksum"
        ),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("chunk_count >= 0", name="chunk_count_non_negative"),
        CheckConstraint("length(checksum_sha256) = 64", name="checksum_length"),
    )


class KnowledgeChunk(TenantMixin, Base):
    """One page-aware text chunk. Its vector lives in ChromaDB under ``embedding_id``."""

    __tablename__ = "knowledge_chunks"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    char_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=sa_text("0")
    )
    embedding_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    chunk_metadata: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )

    document: Mapped["KnowledgeDocument"] = relationship(back_populates="chunks")

    __table_args__ = (
        UniqueConstraint(
            "document_id", "chunk_index", name="uq_knowledge_chunks_document_id_chunk_index"
        ),
        Index("ix_knowledge_chunks_organization_id_document_id", "organization_id", "document_id"),
        CheckConstraint("chunk_index >= 0", name="chunk_index_non_negative"),
        CheckConstraint("page_number >= 1", name="page_number_positive"),
        CheckConstraint("char_count >= 0", name="char_count_non_negative"),
    )
