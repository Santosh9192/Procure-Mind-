"""Document processing status endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import DocumentStatus
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.document import DocumentListResponse, DocumentRead
from app.services import document_service
from app.utils.storage import get_storage

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List uploaded documents and their processing status",
    responses=_AUTH_ERRORS,
)
def list_documents(
    status_filter: DocumentStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_READ)),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    documents, total = document_service.list_documents(
        db,
        organization_id=current_user.organization_id,
        status=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )
    return DocumentListResponse(
        items=[DocumentRead.model_validate(document) for document in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{document_id}/file",
    summary="Download the original stored document for in-app viewing",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Document not found"}},
)
def get_document_file(
    document_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_READ)),
    db: Session = Depends(get_db),
) -> Response:
    document = document_service.get_document(
        db, organization_id=current_user.organization_id, document_id=document_id
    )
    data = get_storage().read(document.storage_key)
    filename = document.original_filename.replace('"', "")
    return Response(
        content=data,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "private, max-age=60",
        },
    )


@router.get(
    "/{document_id}",
    response_model=DocumentRead,
    summary="Get one document and its processing status",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Document not found"}},
)
def get_document(
    document_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_READ)),
    db: Session = Depends(get_db),
) -> DocumentRead:
    document = document_service.get_document(
        db, organization_id=current_user.organization_id, document_id=document_id
    )
    return DocumentRead.model_validate(document)
