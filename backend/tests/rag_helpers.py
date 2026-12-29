"""Helpers for RAG tests: PDF creation and a deterministic honest answer model."""

from __future__ import annotations

import pymupdf

from rag.config import INSUFFICIENT_ANSWER
from rag.retrieval import query_tokens


def make_policy_pdf(pages: list[str]) -> bytes:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        result = page.insert_textbox(
            pymupdf.Rect(50, 50, 545, 790),
            text,
            fontsize=9,
            lineheight=1.25,
        )
        if result < 0:
            document.close()
            raise ValueError("Test page text does not fit on one PDF page.")
    data = document.tobytes()
    document.close()
    return data


class FakeAnswerGenerator:
    """Stands in for Qwen in tests. It answers only when sources overlap the question."""

    def __init__(self) -> None:
        self.captured: list[dict] = []

    def __call__(self, *, question: str, context: str, sources: list, settings=None) -> dict:
        self.captured.append({"question": question, "context": context, "sources": sources})
        tokens = query_tokens(question)
        best_source = None
        best_sentence = ""
        best_score = 0.0
        for source in sources:
            excerpt = " ".join(source.excerpt.split())
            for sentence in _sentences(excerpt):
                score = sum(1 for token in tokens if token in sentence.lower()) / max(len(tokens), 1)
                if score > best_score:
                    best_score = score
                    best_source = source
                    best_sentence = sentence
        if best_source is None or best_score < 0.45:
            return {"insufficient": True, "answer": "", "citations": []}
        return {
            "insufficient": False,
            "answer": best_sentence,
            "citations": [{"source_id": best_source.source_id, "quote": best_sentence}],
        }


class HallucinatingAnswerGenerator:
    """Simulates a model that invents a source, a page number and an amount."""

    def __call__(self, *, question: str, context: str, sources: list, settings=None) -> dict:
        return {
            "insufficient": False,
            "answer": "The approval limit is 500,000 USD under clause 12 on page 9.",
            "citations": [
                {"source_id": 999, "quote": "The approval limit is 500,000 USD under clause 12 on page 9."}
            ],
        }


def _sentences(text: str) -> list[str]:
    parts: list[str] = []
    buffer = ""
    for char in text:
        buffer += char
        if char in ".!?" and len(buffer.strip()) >= 15:
            parts.append(buffer.strip())
            buffer = ""
    if buffer.strip() and len(buffer.strip()) >= 15:
        parts.append(buffer.strip())
    return [part for part in parts if part != INSUFFICIENT_ANSWER]
