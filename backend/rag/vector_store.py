"""Persistent ChromaDB storage for knowledge chunk vectors.

Every vector carries organization_id, document_id, page_number and category as
metadata. Every query filters on organization_id first, so tenants never see each
other's documents.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import get_settings

COLLECTION_METADATA = {"hnsw:space": "cosine"}


class VectorStoreError(Exception):
    """ChromaDB is missing or a store operation failed."""


@dataclass(frozen=True)
class VectorRecord:
    chunk_id: str
    document_id: str
    organization_id: str
    page_number: int
    chunk_index: int
    category: str
    title: str
    content: str


@dataclass(frozen=True)
class VectorHit:
    chunk_id: str
    document_id: str
    page_number: int
    content: str
    relevance: float
    title: str = ""
    category: str = ""


def _build_where(
    *,
    organization_id: str,
    categories: list[str] | None = None,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    clauses: list[dict[str, Any]] = [{"organization_id": organization_id}]
    if categories:
        clauses.append({"category": {"$in": sorted(set(categories))}})
    if document_ids:
        clauses.append({"document_id": {"$in": sorted(set(document_ids))}})
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


class KnowledgeVectorStore:
    def __init__(
        self,
        *,
        persist_dir: str | Path,
        collection_name: str,
        embedding_model: str,
    ) -> None:
        try:
            import chromadb
        except ImportError as exc:  # pragma: no cover - environment guard
            raise VectorStoreError(
                "ChromaDB is not installed. Run pip install chromadb."
            ) from exc
        self.persist_dir = str(persist_dir)
        self.collection_name = collection_name
        self.embedding_model = embedding_model
        Path(self.persist_dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=self.persist_dir)
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={**COLLECTION_METADATA, "embedding_model": embedding_model},
        )

    def upsert(self, records: list[VectorRecord], embeddings: list[list[float]]) -> None:
        if not records:
            return
        if len(records) != len(embeddings):
            raise VectorStoreError("Each chunk needs exactly one vector.")
        try:
            self._collection.upsert(
                ids=[record.chunk_id for record in records],
                embeddings=embeddings,
                documents=[record.content for record in records],
                metadatas=[
                    {
                        "organization_id": record.organization_id,
                        "document_id": record.document_id,
                        "page_number": int(record.page_number),
                        "chunk_index": int(record.chunk_index),
                        "category": record.category,
                        "title": record.title,
                    }
                    for record in records
                ],
            )
        except Exception as exc:
            raise VectorStoreError(f"Vector upsert failed: {exc}") from exc

    def query(
        self,
        embedding: list[float],
        *,
        organization_id: str,
        limit: int,
        categories: list[str] | None = None,
        document_ids: list[str] | None = None,
    ) -> list[VectorHit]:
        where = _build_where(
            organization_id=organization_id,
            categories=categories,
            document_ids=document_ids,
        )
        try:
            result = self._collection.query(
                query_embeddings=[embedding],
                n_results=limit,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            raise VectorStoreError(f"Vector query failed: {exc}") from exc
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        hits: list[VectorHit] = []
        for index, chunk_id in enumerate(ids):
            metadata = metadatas[index] or {}
            distance = float(distances[index]) if index < len(distances) else 1.0
            hits.append(
                VectorHit(
                    chunk_id=str(chunk_id),
                    document_id=str(metadata.get("document_id", "")),
                    page_number=int(metadata.get("page_number", 0)),
                    content=str(documents[index] or ""),
                    relevance=round(max(0.0, min(1.0, 1.0 - distance)), 6),
                    title=str(metadata.get("title", "")),
                    category=str(metadata.get("category", "")),
                )
            )
        return hits

    def delete_document(self, *, organization_id: str, document_id: str) -> None:
        try:
            self._collection.delete(where=_build_where(
                organization_id=organization_id, document_ids=[document_id]
            ))
        except Exception as exc:
            raise VectorStoreError(f"Vector delete failed: {exc}") from exc

    def count(self, *, organization_id: str) -> int:
        try:
            result = self._collection.get(
                where=_build_where(organization_id=organization_id), include=["metadatas"]
            )
        except Exception as exc:
            raise VectorStoreError(f"Vector count failed: {exc}") from exc
        return len(result.get("ids") or [])


_store_cache: dict[tuple[str, str, str], KnowledgeVectorStore] = {}


def get_vector_store() -> KnowledgeVectorStore:
    settings = get_settings()
    key = (str(settings.chroma_path), settings.rag_collection, settings.embedding_model)
    store = _store_cache.get(key)
    if store is None:
        store = KnowledgeVectorStore(
            persist_dir=key[0], collection_name=key[1], embedding_model=key[2]
        )
        _store_cache[key] = store
    return store
