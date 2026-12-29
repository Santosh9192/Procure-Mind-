"""Strict validation of generated answers against the retrieved sources.

The model output is treated as a proposal. Every citation must name a provided
source and copy an exact quote from that source. Every number in the answer must
appear in a cited quote. If any check fails, the answer is replaced by the fixed
refusal text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rag.config import (
    INSUFFICIENT_ANSWER,
    _MAX_ANSWER_CHARS,
    _MAX_QUOTE_CHARS,
    _MIN_QUOTE_CHARS,
)
from rag.prompting import PromptSource

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WHITESPACE = re.compile(r"\s+")
MAX_CITATIONS = 4


@dataclass(frozen=True)
class Evidence:
    document_id: str
    document_title: str
    page_number: int
    supporting_excerpt: str
    relevance: float
    chunk_id: str
    category: str


@dataclass
class GroundedAnswer:
    answer: str
    evidence_status: str
    confidence: float
    citations: list[Evidence] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def is_grounded(self) -> bool:
        return self.evidence_status == "sufficient"


def _normalize(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()


def _numbers(text: str) -> set[str]:
    values: set[str] = set()
    for match in _NUMBER.finditer(text):
        canonical = match.group(0).replace(",", "").rstrip(".")
        if canonical and canonical != ".":
            values.add(canonical)
    return values


def refusal(reason: str, *, extra: list[str] | None = None) -> GroundedAnswer:
    reasons = [reason] + (extra or [])
    return GroundedAnswer(
        answer=INSUFFICIENT_ANSWER,
        evidence_status="insufficient",
        confidence=0.0,
        citations=[],
        reasons=reasons,
    )


def validate_answer(payload: dict, sources: list[PromptSource]) -> GroundedAnswer:
    if not isinstance(payload, dict):
        return refusal("invalid_payload")
    if payload.get("insufficient") is True:
        return refusal("model_reported_insufficient")

    raw_answer = payload.get("answer")
    if not isinstance(raw_answer, str) or not raw_answer.strip():
        return refusal("empty_answer")
    answer = _normalize(raw_answer)
    if len(answer) > _MAX_ANSWER_CHARS:
        answer = answer[:_MAX_ANSWER_CHARS].rsplit(" ", 1)[0] + " ..."

    by_id = {source.source_id: source for source in sources}
    raw_citations = payload.get("citations")
    if not isinstance(raw_citations, list) or not raw_citations:
        return refusal("no_citations")

    accepted: list[Evidence] = []
    reasons: list[str] = []
    seen_quotes: set[str] = set()
    for item in raw_citations:
        if not isinstance(item, dict):
            reasons.append("invalid_citation_format")
            continue
        try:
            source_id = int(item.get("source_id"))
        except (TypeError, ValueError):
            reasons.append("invalid_source_id")
            continue
        source = by_id.get(source_id)
        if source is None:
            # The model named a source that was not provided. Never trust it.
            reasons.append(f"unknown_source:{source_id}")
            continue
        raw_quote = item.get("quote")
        if not isinstance(raw_quote, str):
            reasons.append("missing_quote")
            continue
        quote = _normalize(raw_quote)
        if len(quote) < _MIN_QUOTE_CHARS:
            reasons.append("quote_too_short")
            continue
        chunk_text = _normalize(source.chunk.content)
        if quote not in chunk_text:
            reasons.append("quote_not_in_source")
            continue
        quote = quote[:_MAX_QUOTE_CHARS].rstrip()
        if quote in seen_quotes:
            continue
        seen_quotes.add(quote)
        accepted.append(
            Evidence(
                document_id=source.chunk.document_id,
                document_title=source.chunk.title,
                page_number=source.chunk.page_number,
                supporting_excerpt=quote,
                relevance=round(source.chunk.relevance, 4),
                chunk_id=source.chunk.chunk_id,
                category=source.chunk.category,
            )
        )
        if len(accepted) >= MAX_CITATIONS:
            break

    if not accepted:
        return refusal("no_valid_citations", extra=reasons)

    cited_text = " ".join(evidence.supporting_excerpt for evidence in accepted)
    supported_numbers = _numbers(cited_text)
    unsupported = sorted(_numbers(answer) - supported_numbers)
    if unsupported:
        return refusal("unsupported_number", extra=reasons + [f"number:{value}" for value in unsupported])

    mean_relevance = sum(evidence.relevance for evidence in accepted) / len(accepted)
    coverage = sum(len(evidence.supporting_excerpt) for evidence in accepted) / max(
        len(answer), 1
    )
    confidence = min(1.0, round(0.85 * mean_relevance + 0.15 * min(1.0, coverage), 3))
    return GroundedAnswer(
        answer=answer,
        evidence_status="sufficient",
        confidence=confidence,
        citations=accepted,
        reasons=reasons,
    )
