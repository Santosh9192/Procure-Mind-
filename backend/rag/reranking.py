"""Optional lightweight reranking.

The reranker is lexical and deterministic: it rewards coverage of the question
terms and exact phrase matches. It adds no model to memory, which keeps the
16 GB RAM target safe.
"""

from __future__ import annotations

from rag.retrieval import RetrievedChunk, query_tokens


def rerank(
    chunks: list[RetrievedChunk],
    *,
    query: str,
    top_k: int,
    min_relevance: float,
    weight: float = 0.3,
) -> list[RetrievedChunk]:
    tokens = query_tokens(query)
    lowered = query.lower().strip()
    for chunk in chunks:
        haystack = chunk.content.lower()
        coverage = sum(1 for token in tokens if token in haystack) / len(tokens) if tokens else 0.0
        phrase_bonus = 0.1 if len(lowered) >= 8 and lowered in haystack else 0.0
        lexical = min(1.0, coverage + phrase_bonus)
        chunk.relevance = round(
            max(0.0, min(1.0, (1.0 - weight) * chunk.relevance + weight * lexical)), 6
        )
    ranked = sorted(chunks, key=lambda item: item.relevance, reverse=True)
    return [item for item in ranked if item.relevance >= min_relevance][:top_k]
