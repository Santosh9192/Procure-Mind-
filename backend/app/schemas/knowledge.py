"""Request/response schemas for procurement knowledge documents and RAG queries."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import KnowledgeCategory, KnowledgeStatus


class KnowledgeDocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    uploaded_by_user_id: uuid.UUID | None
    title: str
    category: KnowledgeCategory
    original_filename: str
    mime_type: str
    checksum_sha256: str
    size_bytes: int | None
    page_count: int | None
    chunk_count: int
    status: KnowledgeStatus
    processing_error: str | None
    created_at: datetime
    updated_at: datetime


class KnowledgeUploadResponse(BaseModel):
    document: KnowledgeDocumentRead


class KnowledgeDocumentListResponse(BaseModel):
    items: list[KnowledgeDocumentRead]
    total: int
    limit: int
    offset: int


class KnowledgeQueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=10)
    categories: list[KnowledgeCategory] | None = Field(
        default=None, description="Restrict retrieval to these document categories."
    )
    document_ids: list[uuid.UUID] | None = Field(
        default=None, description="Restrict retrieval to these documents."
    )

    @field_validator("question")
    @classmethod
    def _question_not_blank(cls, value: str) -> str:
        question = " ".join(value.split())
        if len(question) < 3:
            raise ValueError("question must contain at least 3 characters")
        return question


class KnowledgeCitation(BaseModel):
    document_id: uuid.UUID
    document_title: str
    category: KnowledgeCategory
    page_number: int = Field(ge=1)
    supporting_excerpt: str
    relevance: float = Field(ge=0.0, le=1.0)
    chunk_id: str


class KnowledgeQueryResponse(BaseModel):
    answer: str
    evidence_status: Literal["sufficient", "insufficient"]
    confidence: float = Field(ge=0.0, le=1.0)
    citations: list[KnowledgeCitation]
    retrieved_chunks: int
    model: str
    disclaimer: str
