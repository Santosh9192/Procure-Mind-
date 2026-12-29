from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import DocumentStatus, DocumentType


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    invoice_id: uuid.UUID | None
    uploaded_by_user_id: uuid.UUID | None
    title: str
    doc_type: DocumentType
    original_filename: str
    mime_type: str
    checksum_sha256: str
    size_bytes: int | None
    page_count: int | None
    status: DocumentStatus
    processing_error: str | None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentRead]
    total: int
    limit: int
    offset: int
