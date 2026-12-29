"""Document listing and status tracking."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.document import Document
from app.models.enums import DocumentStatus


def list_documents(
    db: Session,
    *,
    organization_id: uuid.UUID,
    status: DocumentStatus | None = None,
    search: str | None = None,
    limit: int,
    offset: int,
) -> tuple[list[Document], int]:
    filters = [Document.organization_id == organization_id]
    if status is not None:
        filters.append(Document.status == status)
    if search:
        term = f"%{search.strip()}%"
        filters.append(or_(Document.original_filename.ilike(term), Document.title.ilike(term)))
    total = db.scalar(select(func.count()).select_from(Document).where(*filters))
    rows = db.scalars(
        select(Document)
        .where(*filters)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total or 0)


def get_document(db: Session, *, organization_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    document = db.scalar(
        select(Document).where(Document.id == document_id, Document.organization_id == organization_id)
    )
    if document is None:
        raise NotFoundError("Document not found.", code="document_not_found")
    return document
