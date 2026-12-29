"""Dense and hybrid retrieval over indexed knowledge chunks.

Dense retrieval uses ChromaDB cosine similarity. Hybrid retrieval adds a lexical
candidate list (provided by the caller from PostgreSQL) and fuses both lists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable

from rag.embeddings import Embedder
from rag.vector_store import KnowledgeVectorStore

_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-]{2,}")
STOPWORDS = frozenset(
    "the and for with from that this these those are was were has have had not but you your "
    "our their its into per any all may can shall must should will under over about which what "
    "when where who whom how does did do is to of in on at by as or if than then there here".split()
)


def query_tokens(text: str) -> list[str]:
    seen: list[str] = []
    for token in _TOKEN.findall(text.lower()):
        if token in STOPWORDS or token in seen:
            continue
        seen.append(token)
    return seen


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    title: str
    category: str
    page_number: int
    content: str
    dense_relevance: float = 0.0
    lexical_score: float = 0.0
    relevance: float = 0.0


@dataclass(frozen=True)
class LexicalHit:
    chunk_id: str
    document_id: str
    title: str
    category: str
    page_number: int
    content: str
    score: float


LexicalSearch = Callable[[list[str], int], list[LexicalHit]]


def _coverage(tokens: Iterable[str], text: str) -> float:
    token_list = list(tokens)
    if not token_list:
        return 0.0
    haystack = text.lower()
    matched = sum(1 for token in token_list if token in haystack)
    return matched / len(token_list)


def retrieve(
    *,
    store: KnowledgeVectorStore,
    embedder: Embedder,
    organization_id: str,
    query: str,
    lexical_search: LexicalSearch | None,
    top_k: int,
    candidate_k: int,
    alpha: float,
    min_relevance: float,
    categories: list[str] | None = None,
    document_ids: list[str] | None = None,
) -> list[RetrievedChunk]:
    """Return ranked chunks. Never queries outside the given organization."""
    tokens = query_tokens(query)
    if not tokens:
        return []
    vector = embedder.encode([query])[0]
    dense_hits = store.query(
        vector,
        organization_id=organization_id,
        limit=candidate_k,
        categories=categories,
        document_ids=document_ids,
    )

    candidates: dict[str, RetrievedChunk] = {}
    for hit in dense_hits:
        candidates[hit.chunk_id] = RetrievedChunk(
            chunk_id=hit.chunk_id,
            document_id=hit.document_id,
            title=hit.title,
            category=hit.category,
            page_number=hit.page_number,
            content=hit.content,
            dense_relevance=hit.relevance,
        )

    if lexical_search is not None:
        for hit in lexical_search(tokens, candidate_k):
            existing = candidates.get(hit.chunk_id)
            if existing is None:
                candidates[hit.chunk_id] = RetrievedChunk(
                    chunk_id=hit.chunk_id,
                    document_id=hit.document_id,
                    title=hit.title,
                    category=hit.category,
                    page_number=hit.page_number,
                    content=hit.content,
                    lexical_score=hit.score,
                )
            else:
                existing.lexical_score = max(existing.lexical_score, hit.score)
                existing.title = existing.title or hit.title
                existing.category = existing.category or hit.category
                existing.page_number = existing.page_number or hit.page_number
                existing.content = existing.content or hit.content

    for candidate in candidates.values():
        candidate.dense_relevance = max(0.0, min(1.0, candidate.dense_relevance))
        candidate.lexical_score = max(0.0, min(1.0, candidate.lexical_score))
        candidate.relevance = round(
            alpha * candidate.dense_relevance + (1.0 - alpha) * candidate.lexical_score, 6
        )

    ranked = sorted(candidates.values(), key=lambda item: item.relevance, reverse=True)
    relevant = [item for item in ranked if item.relevance >= min_relevance]
    return relevant[: max(top_k * 3, top_k)]
