"""Procurement knowledge upload, listing, deletion, reindexing and RAG queries."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.config import get_settings
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.enums import KnowledgeCategory
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.knowledge import (
    KnowledgeDocumentListResponse,
    KnowledgeDocumentRead,
    KnowledgeQueryRequest,
    KnowledgeQueryResponse,
    KnowledgeUploadResponse,
)
from app.services import knowledge_service
from app.services.audit_service import AuditContext

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}


@router.post(
    "/upload",
    response_model=KnowledgeUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and index a procurement knowledge PDF",
    description=(
        "Extracts the PDF text layer, splits it into page-aware chunks, creates embeddings and "
        "stores the vectors in ChromaDB for the caller's organization."
    ),
    responses={
        **_AUTH_ERRORS,
        400: {"model": ErrorResponse, "description": "Invalid or damaged PDF"},
        409: {"model": ErrorResponse, "description": "Document already indexed"},
        413: {"model": ErrorResponse, "description": "File too large"},
        415: {"model": ErrorResponse, "description": "Unsupported file type"},
        422: {"model": ErrorResponse, "description": "No usable text in the PDF"},
        503: {"model": ErrorResponse, "description": "Embedding model or ChromaDB unavailable"},
    },
)
async def upload_knowledge_document(
    file: UploadFile = File(..., description="Procurement document: PDF only"),
    category: KnowledgeCategory = Form(..., description="Document category"),
    title: str | None = Form(default=None, max_length=255),
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> KnowledgeUploadResponse:
    settings = get_settings()
    try:
        data = await file.read(settings.max_upload_size_bytes + 1)
    finally:
        await file.close()
    document = knowledge_service.upload_document(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        filename=file.filename,
        content_type=file.content_type,
        title=title,
        category=category,
        data=data,
        context=context,
    )
    return KnowledgeUploadResponse(document=KnowledgeDocumentRead.model_validate(document))


@router.get(
    "/documents",
    response_model=KnowledgeDocumentListResponse,
    summary="List indexed procurement knowledge documents",
    responses=_AUTH_ERRORS,
)
def list_knowledge_documents(
    category: KnowledgeCategory | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_READ)),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentListResponse:
    documents, total = knowledge_service.list_documents(
        db,
        organization_id=current_user.organization_id,
        category=category,
        search=search,
        limit=limit,
        offset=offset,
    )
    return knowledge_service.document_list_response(
        documents, total=total, limit=limit, offset=offset
    )


@router.get(
    "/documents/{document_id}",
    response_model=KnowledgeDocumentRead,
    summary="Get one knowledge document and its indexing status",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Document not found"}},
)
def get_knowledge_document(
    document_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_READ)),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentRead:
    document = knowledge_service.get_document(
        db, organization_id=current_user.organization_id, document_id=document_id
    )
    return KnowledgeDocumentRead.model_validate(document)


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a knowledge document and its vectors",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Document not found"}},
)
def delete_knowledge_document(
    document_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> Response:
    knowledge_service.delete_document(
        db,
        organization_id=current_user.organization_id,
        document_id=document_id,
        actor=current_user,
        context=context,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/documents/{document_id}/reindex",
    response_model=KnowledgeDocumentRead,
    summary="Re-extract, re-chunk and re-embed one knowledge document",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Document not found"}},
)
def reindex_knowledge_document(
    document_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_WRITE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> KnowledgeDocumentRead:
    document = knowledge_service.reindex_document(
        db,
        organization_id=current_user.organization_id,
        document_id=document_id,
        actor=current_user,
        context=context,
    )
    return KnowledgeDocumentRead.model_validate(document)


@router.post(
    "/query",
    response_model=KnowledgeQueryResponse,
    summary="Ask a question grounded in the organization's procurement documents",
    description=(
        "Retrieves relevant chunks with hybrid search, optionally reranks them, asks the local "
        "Ollama model, and validates every citation and number before returning an answer. "
        "When evidence is missing the fixed refusal text is returned."
    ),
    responses={
        **_AUTH_ERRORS,
        503: {"model": ErrorResponse, "description": "Local model or retrieval unavailable"},
    },
)
def query_knowledge(
    payload: KnowledgeQueryRequest,
    current_user: User = Depends(require_permission(Permission.DOCUMENTS_READ)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> KnowledgeQueryResponse:
    return knowledge_service.query_knowledge(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        payload=payload,
        context=context,
    )
