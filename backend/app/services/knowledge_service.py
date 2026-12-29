"""Knowledge upload, indexing, retrieval and grounded answering.

The database and file storage hold the document text and chunk rows. ChromaDB
holds the vectors. Every read and write is scoped to the caller's organization.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    UnprocessableError,
    UnsupportedMediaTypeError,
)
from app.models.enums import KnowledgeCategory, KnowledgeStatus
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.models.user import User
from app.schemas.knowledge import (
    KnowledgeCitation,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentRead,
    KnowledgeQueryRequest,
    KnowledgeQueryResponse,
)
from app.services import audit_service
from app.services.audit_service import AuditContext
from app.utils.file_validation import sanitize_filename, validate_upload_file
from app.utils.hashing import sha256_bytes
from app.utils.storage import get_storage
from rag import embeddings, generation, prompting, reranking, retrieval, validation, vector_store
from rag.chunking import chunk_document_pages
from rag.config import INSUFFICIENT_ANSWER, RAG_DISCLAIMER
from rag.embeddings import EmbeddingError
from rag.extraction import KnowledgeExtractionError, extract_pdf_pages
from rag.vector_store import VectorRecord, VectorStoreError

logger = logging.getLogger("procuremind.knowledge")

_INSUFFICIENT_CODE_NOTE = "knowledge.answer_insufficient"


def _ensure_enabled() -> None:
    if not get_settings().rag_enabled:
        raise ServiceUnavailableError(
            "Knowledge retrieval is disabled.", code="rag_disabled"
        )


def _storage_key(*, organization_id: uuid.UUID, document_id: uuid.UUID, extension: str) -> str:
    return f"orgs/{organization_id}/knowledge/{document_id}/original{extension}"


def _vector_records(document: KnowledgeDocument, chunks: list[KnowledgeChunk]) -> list[VectorRecord]:
    return [
        VectorRecord(
            chunk_id=str(chunk.id),
            document_id=str(document.id),
            organization_id=str(document.organization_id),
            page_number=int(chunk.page_number),
            chunk_index=int(chunk.chunk_index),
            category=str(document.category),
            title=document.title,
            content=chunk.content,
        )
        for chunk in chunks
    ]


def _embed_and_store(document: KnowledgeDocument, chunks: list[KnowledgeChunk]) -> None:
    embedder = embeddings.get_embedder()
    vectors = embedder.encode([chunk.content for chunk in chunks])
    vector_store.get_vector_store().upsert(_vector_records(document, chunks), vectors)


def _build_chunks(
    document: KnowledgeDocument, chunks: list[Any], *, embedding_model: str
) -> list[KnowledgeChunk]:
    rows: list[KnowledgeChunk] = []
    for chunk in chunks:
        rows.append(
            KnowledgeChunk(
                id=uuid.uuid4(),
                organization_id=document.organization_id,
                document_id=document.id,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                content=chunk.content,
                char_count=chunk.char_count,
                chunk_metadata={"embedding_model": embedding_model, "char_start": chunk.char_start},
            )
        )
    for row in rows:
        row.embedding_id = str(row.id)
    return rows


def upload_document(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    filename: str | None,
    content_type: str | None,
    title: str | None,
    category: KnowledgeCategory,
    data: bytes,
    context: AuditContext | None = None,
) -> KnowledgeDocument:
    _ensure_enabled()
    settings = get_settings()
    validated = validate_upload_file(
        filename=filename,
        declared_content_type=content_type,
        data=data,
        max_size_bytes=settings.max_upload_size_bytes,
        max_pdf_pages=settings.max_pdf_pages,
    )
    if validated.mime_type != "application/pdf":
        raise UnsupportedMediaTypeError(
            "Knowledge documents must be PDF files.", code="unsupported_file_type"
        )

    checksum = sha256_bytes(data)
    duplicate = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.checksum_sha256 == checksum,
        )
    )
    if duplicate is not None:
        raise ConflictError(
            "This document is already in the knowledge base.",
            code="duplicate_knowledge_document",
            details={"document_id": str(duplicate.id)},
        )

    try:
        extracted = extract_pdf_pages(data, settings=settings)
    except KnowledgeExtractionError as exc:
        raise UnprocessableError(exc.message, code=exc.code) from exc
    chunks = chunk_document_pages(
        extracted.pages,
        chunk_size=settings.rag_chunk_size,
        overlap=settings.rag_chunk_overlap,
    )
    if not chunks:
        raise UnprocessableError(
            "The document has no usable text.", code="no_chunks"
        )

    document_id = uuid.uuid4()
    display_name = sanitize_filename(filename or "document.pdf")
    display_title = (title or "").strip() or display_name.rsplit(".", 1)[0]
    storage_key = _storage_key(
        organization_id=organization_id, document_id=document_id, extension=validated.extension
    )
    try:
        get_storage().save_raw(storage_key, data)
    except Exception as exc:
        raise ServiceUnavailableError(
            "The document could not be stored.", code="storage_error"
        ) from exc

    document = KnowledgeDocument(
        id=document_id,
        organization_id=organization_id,
        uploaded_by_user_id=actor.id,
        title=display_title[:255],
        category=category,
        original_filename=display_name,
        mime_type=validated.mime_type,
        storage_key=storage_key,
        checksum_sha256=checksum,
        size_bytes=len(data),
        page_count=extracted.page_count,
        chunk_count=len(chunks),
        status=KnowledgeStatus.PROCESSING,
        doc_metadata={
            "extraction": "pdf_text",
            "embedding_model": settings.embedding_model,
            "chunk_size": settings.rag_chunk_size,
            "chunk_overlap": settings.rag_chunk_overlap,
        },
    )
    chunk_rows = _build_chunks(
        document, chunks, embedding_model=settings.embedding_model
    )
    db.add(document)
    db.flush()
    db.add_all(chunk_rows)
    db.flush()

    try:
        _embed_and_store(document, chunk_rows)
    except (EmbeddingError, VectorStoreError) as exc:
        logger.warning(
            "knowledge.indexing_failed",
            extra={"event": "knowledge.indexing_failed", "document_id": str(document.id)},
        )
        db.rollback()
        document = db.get(KnowledgeDocument, document_id)
        if document is not None:
            document.status = KnowledgeStatus.FAILED
            document.processing_error = str(exc)[:2000]
            document.chunk_count = 0
            db.commit()
        get_storage().delete(storage_key)
        raise ServiceUnavailableError(
            "The document could not be indexed. Check the embedding model and ChromaDB.",
            code="indexing_failed",
        ) from exc

    document.status = KnowledgeStatus.INDEXED
    document.processing_error = None
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="knowledge.document_indexed",
        entity_type="knowledge_document",
        entity_id=document.id,
        description=f"Knowledge document '{document.title}' was indexed.",
        metadata={
            "category": str(category),
            "page_count": extracted.page_count,
            "chunk_count": len(chunk_rows),
            "embedding_model": settings.embedding_model,
        },
        context=context,
    )
    db.commit()
    db.refresh(document)
    return document


def list_documents(
    db: Session,
    *,
    organization_id: uuid.UUID,
    category: KnowledgeCategory | None = None,
    search: str | None = None,
    limit: int,
    offset: int,
) -> tuple[list[KnowledgeDocument], int]:
    filters = [KnowledgeDocument.organization_id == organization_id]
    if category is not None:
        filters.append(KnowledgeDocument.category == category)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                KnowledgeDocument.title.ilike(term),
                KnowledgeDocument.original_filename.ilike(term),
            )
        )
    total = db.scalar(select(func.count()).select_from(KnowledgeDocument).where(*filters)) or 0
    rows = db.scalars(
        select(KnowledgeDocument)
        .where(*filters)
        .order_by(KnowledgeDocument.created_at.desc(), KnowledgeDocument.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def get_document(
    db: Session, *, organization_id: uuid.UUID, document_id: uuid.UUID
) -> KnowledgeDocument:
    document = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.organization_id == organization_id,
        )
    )
    if document is None:
        raise NotFoundError("Knowledge document not found.", code="knowledge_document_not_found")
    return document


def delete_document(
    db: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    actor: User,
    context: AuditContext | None = None,
) -> None:
    document = get_document(db, organization_id=organization_id, document_id=document_id)
    try:
        vector_store.get_vector_store().delete_document(
            organization_id=str(organization_id), document_id=str(document_id)
        )
    except VectorStoreError as exc:
        raise ServiceUnavailableError(
            "The document vectors could not be deleted.", code="vector_delete_failed"
        ) from exc
    storage_key = document.storage_key
    title = document.title
    db.delete(document)
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="knowledge.document_deleted",
        entity_type="knowledge_document",
        entity_id=document_id,
        description=f"Knowledge document '{title}' was deleted.",
        metadata={},
        context=context,
    )
    db.commit()
    get_storage().delete(storage_key)


def reindex_document(
    db: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    actor: User,
    context: AuditContext | None = None,
) -> KnowledgeDocument:
    _ensure_enabled()
    settings = get_settings()
    document = get_document(db, organization_id=organization_id, document_id=document_id)
    try:
        data = get_storage().read(document.storage_key)
        extracted = extract_pdf_pages(data, settings=settings)
    except KnowledgeExtractionError as exc:
        document.status = KnowledgeStatus.FAILED
        document.processing_error = exc.message[:2000]
        db.commit()
        raise UnprocessableError(exc.message, code=exc.code) from exc
    except OSError as exc:
        raise ServiceUnavailableError(
            "The stored document could not be read.", code="storage_error"
        ) from exc

    chunks = chunk_document_pages(
        extracted.pages,
        chunk_size=settings.rag_chunk_size,
        overlap=settings.rag_chunk_overlap,
    )
    if not chunks:
        raise UnprocessableError("The document has no usable text.", code="no_chunks")

    try:
        vector_store.get_vector_store().delete_document(
            organization_id=str(organization_id), document_id=str(document_id)
        )
    except VectorStoreError as exc:
        raise ServiceUnavailableError(
            "The old vectors could not be deleted.", code="vector_delete_failed"
        ) from exc

    db.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeChunk.document_id == document_id,
        )
    )
    chunk_rows = _build_chunks(document, chunks, embedding_model=settings.embedding_model)
    db.add_all(chunk_rows)
    db.flush()
    try:
        _embed_and_store(document, chunk_rows)
    except (EmbeddingError, VectorStoreError) as exc:
        document.status = KnowledgeStatus.FAILED
        document.processing_error = str(exc)[:2000]
        db.commit()
        raise ServiceUnavailableError(
            "The document could not be reindexed.", code="indexing_failed"
        ) from exc

    document.page_count = extracted.page_count
    document.chunk_count = len(chunk_rows)
    document.status = KnowledgeStatus.INDEXED
    document.processing_error = None
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="knowledge.document_reindexed",
        entity_type="knowledge_document",
        entity_id=document.id,
        description=f"Knowledge document '{document.title}' was reindexed.",
        metadata={"chunk_count": len(chunk_rows)},
        context=context,
    )
    db.commit()
    db.refresh(document)
    return document


# ---------------------------------------------------------------------------
# Retrieval and answering
# ---------------------------------------------------------------------------


def _lexical_search(
    db: Session,
    *,
    organization_id: uuid.UUID,
    categories: list[str] | None,
    document_ids: list[uuid.UUID] | None,
):
    def search(tokens: list[str], limit: int) -> list[retrieval.LexicalHit]:
        filters = [
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeDocument.status == KnowledgeStatus.INDEXED,
            or_(*[KnowledgeChunk.content.ilike(f"%{token}%") for token in tokens]),
        ]
        if categories:
            filters.append(KnowledgeDocument.category.in_(categories))
        if document_ids:
            filters.append(KnowledgeDocument.id.in_(document_ids))
        rows = db.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
            .where(*filters)
            .limit(200)
        ).all()
        hits: list[retrieval.LexicalHit] = []
        for chunk, document in rows:
            haystack = chunk.content.lower()
            matched = sum(1 for token in tokens if token in haystack)
            score = matched / len(tokens) if tokens else 0.0
            hits.append(
                retrieval.LexicalHit(
                    chunk_id=str(chunk.id),
                    document_id=str(document.id),
                    title=document.title,
                    category=str(document.category),
                    page_number=chunk.page_number,
                    content=chunk.content,
                    score=min(1.0, score),
                )
            )
        hits.sort(key=lambda item: item.score, reverse=True)
        return hits[:limit]

    return search


def _hydrate_chunks(
    db: Session,
    *,
    organization_id: uuid.UUID,
    chunks: list[retrieval.RetrievedChunk],
) -> list[retrieval.RetrievedChunk]:
    """Drop orphan vectors and load authoritative title, category and text from the DB."""
    ids: list[uuid.UUID] = []
    for chunk in chunks:
        try:
            ids.append(uuid.UUID(chunk.chunk_id))
        except ValueError:
            continue
    if not ids:
        return []
    rows = db.execute(
        select(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(
            KnowledgeChunk.id.in_(ids),
            KnowledgeChunk.organization_id == organization_id,
            KnowledgeDocument.organization_id == organization_id,
            KnowledgeDocument.status == KnowledgeStatus.INDEXED,
        )
    ).all()
    by_id = {str(chunk.id): (chunk, document) for chunk, document in rows}
    hydrated: list[retrieval.RetrievedChunk] = []
    for item in chunks:
        pair = by_id.get(item.chunk_id)
        if pair is None:
            continue
        chunk, document = pair
        item.title = document.title
        item.category = str(document.category)
        item.page_number = chunk.page_number
        item.content = chunk.content
        hydrated.append(item)
    hydrated.sort(key=lambda entry: entry.relevance, reverse=True)
    return hydrated


def search_documents(
    db: Session,
    *,
    organization_id: uuid.UUID,
    query: str,
    top_k: int = 3,
    categories: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Read-only retrieval used by investigation tools. No model call, no writes.

    Every result points to a stored knowledge chunk with a real page number.
    """
    _ensure_enabled()
    settings = get_settings()
    retrieval_floor = (
        settings.rag_min_relevance * 0.5
        if settings.rag_rerank_enabled
        else settings.rag_min_relevance
    )
    try:
        candidates = retrieval.retrieve(
            store=vector_store.get_vector_store(),
            embedder=embeddings.get_embedder(),
            organization_id=str(organization_id),
            query=query,
            lexical_search=_lexical_search(
                db, organization_id=organization_id, categories=categories, document_ids=None
            ),
            top_k=top_k,
            candidate_k=settings.rag_candidate_k,
            alpha=settings.rag_hybrid_alpha,
            min_relevance=retrieval_floor,
            categories=categories,
        )
    except (EmbeddingError, VectorStoreError) as exc:
        raise ServiceUnavailableError(
            "Knowledge retrieval is unavailable. Check the embedding model and ChromaDB.",
            code="retrieval_unavailable",
        ) from exc

    chunks = _hydrate_chunks(db, organization_id=organization_id, chunks=candidates)
    if settings.rag_rerank_enabled and chunks:
        chunks = reranking.rerank(
            chunks, query=query, top_k=top_k, min_relevance=settings.rag_min_relevance
        )
    else:
        chunks = chunks[:top_k]
    return [
        {
            "document_id": str(chunk.document_id),
            "chunk_id": chunk.chunk_id,
            "title": chunk.title,
            "category": chunk.category,
            "page_number": chunk.page_number,
            "excerpt": prompting.sanitize_untrusted_text(chunk.content)[:700],
            "relevance": chunk.relevance,
        }
        for chunk in chunks
    ]


def _insufficient_response(*, model: str, retrieved: int = 0) -> KnowledgeQueryResponse:
    return KnowledgeQueryResponse(
        answer=INSUFFICIENT_ANSWER,
        evidence_status="insufficient",
        confidence=0.0,
        citations=[],
        retrieved_chunks=retrieved,
        model=model,
        disclaimer=RAG_DISCLAIMER,
    )


def query_knowledge(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    payload: KnowledgeQueryRequest,
    context: AuditContext | None = None,
) -> KnowledgeQueryResponse:
    _ensure_enabled()
    settings = get_settings()
    categories = [str(category) for category in payload.categories] if payload.categories else None
    document_ids = payload.document_ids or None

    # With reranking on, keep a wider candidate pool and let the reranker apply the
    # configured cutoff. Without reranking, the retrieval cutoff applies directly.
    retrieval_floor = (
        settings.rag_min_relevance * 0.5
        if settings.rag_rerank_enabled
        else settings.rag_min_relevance
    )
    try:
        embedder = embeddings.get_embedder()
        store = vector_store.get_vector_store()
        candidates = retrieval.retrieve(
            store=store,
            embedder=embedder,
            organization_id=str(organization_id),
            query=payload.question,
            lexical_search=_lexical_search(
                db,
                organization_id=organization_id,
                categories=categories,
                document_ids=document_ids,
            ),
            top_k=settings.rag_top_k,
            candidate_k=settings.rag_candidate_k,
            alpha=settings.rag_hybrid_alpha,
            min_relevance=retrieval_floor,
            categories=categories,
            document_ids=[str(value) for value in document_ids] if document_ids else None,
        )
    except (EmbeddingError, VectorStoreError) as exc:
        raise ServiceUnavailableError(
            "Knowledge retrieval is unavailable. Check the embedding model and ChromaDB.",
            code="retrieval_unavailable",
        ) from exc

    chunks = _hydrate_chunks(db, organization_id=organization_id, chunks=candidates)
    if settings.rag_rerank_enabled and chunks:
        chunks = reranking.rerank(
            chunks,
            query=payload.question,
            top_k=payload.top_k,
            min_relevance=settings.rag_min_relevance,
        )
    else:
        chunks = chunks[: payload.top_k]

    if not chunks:
        _audit_query(
            db,
            organization_id=organization_id,
            actor=actor,
            payload=payload,
            retrieved=0,
            evidence_status="insufficient",
            citation_ids=[],
            context=context,
        )
        return _insufficient_response(model=settings.ollama_model)

    context_text, sources = prompting.build_sources(
        chunks,
        max_excerpt_chars=settings.rag_max_excerpt_chars,
        max_context_chars=settings.rag_max_context_chars,
    )
    if not sources:
        return _insufficient_response(model=settings.ollama_model, retrieved=len(chunks))

    try:
        payload_answer = generation.generate_answer(
            question=payload.question,
            context=context_text,
            sources=sources,
            settings=settings,
        )
    except generation.KnowledgeLLMUnavailable as exc:
        raise ServiceUnavailableError(
            "The local language model is unavailable. Start Ollama and pull "
            f"{settings.ollama_model}.",
            code="llm_unavailable",
        ) from exc
    except generation.KnowledgeLLMError as exc:
        raise ServiceUnavailableError(
            "The local language model returned an unusable response.",
            code="llm_response_error",
        ) from exc

    grounded = validation.validate_answer(payload_answer, sources)
    citations = [
        KnowledgeCitation(
            document_id=uuid.UUID(evidence.document_id),
            document_title=evidence.document_title,
            category=KnowledgeCategory(evidence.category),
            page_number=evidence.page_number,
            supporting_excerpt=evidence.supporting_excerpt,
            relevance=evidence.relevance,
            chunk_id=evidence.chunk_id,
        )
        for evidence in grounded.citations
    ]
    _audit_query(
        db,
        organization_id=organization_id,
        actor=actor,
        payload=payload,
        retrieved=len(sources),
        evidence_status=grounded.evidence_status,
        citation_ids=[citation.document_id for citation in citations],
        context=context,
    )
    if not grounded.is_grounded:
        logger.info(
            _INSUFFICIENT_CODE_NOTE,
            extra={
                "event": _INSUFFICIENT_CODE_NOTE,
                "reasons": grounded.reasons[:5],
                "retrieved": len(sources),
            },
        )
    return KnowledgeQueryResponse(
        answer=grounded.answer,
        evidence_status=grounded.evidence_status,
        confidence=grounded.confidence,
        citations=citations,
        retrieved_chunks=len(sources),
        model=settings.ollama_model,
        disclaimer=RAG_DISCLAIMER,
    )


def _audit_query(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    payload: KnowledgeQueryRequest,
    retrieved: int,
    evidence_status: str,
    citation_ids: list[uuid.UUID],
    context: AuditContext | None,
) -> None:
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="knowledge.query_answered",
        entity_type="knowledge_query",
        entity_id=None,
        description="A procurement knowledge question was answered.",
        metadata={
            "question_chars": len(payload.question),
            "retrieved_chunks": retrieved,
            "evidence_status": evidence_status,
            "citation_document_ids": [str(value) for value in citation_ids],
            "categories": [str(value) for value in payload.categories or []],
        },
        context=context,
    )
    db.commit()


def document_list_response(
    documents: list[KnowledgeDocument], *, total: int, limit: int, offset: int
) -> KnowledgeDocumentListResponse:
    return KnowledgeDocumentListResponse(
        items=[KnowledgeDocumentRead.model_validate(document) for document in documents],
        total=total,
        limit=limit,
        offset=offset,
    )
