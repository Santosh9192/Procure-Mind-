"""Page-aware text chunking for procurement documents.

Chunks never cross a page boundary, so every citation has an exact page number.
The default chunk size is about 700 characters with about 100 characters of overlap.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_WHITESPACE = re.compile(r"[ \t\u00a0]+")
_EXCESS_NEWLINES = re.compile(r"\n{3,}")
_SENTENCE_BREAKS = ("\n\n", ". ", "! ", "? ", "; ", "\n")


@dataclass(frozen=True)
class TextChunk:
    """One chunk of one PDF page."""

    chunk_index: int
    page_number: int
    content: str
    char_start: int
    char_end: int

    @property
    def char_count(self) -> int:
        return len(self.content)


def normalize_page_text(text: str) -> str:
    """Collapse inline whitespace but keep paragraph breaks."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _WHITESPACE.sub(" ", cleaned)
    cleaned = _EXCESS_NEWLINES.sub("\n\n", cleaned)
    return cleaned.strip()


def _find_break(text: str, *, start: int, end: int, minimum: int) -> int:
    """Find the best break position between ``minimum`` and ``end``."""
    window = text[minimum:end]
    best = -1
    for marker in _SENTENCE_BREAKS:
        index = window.rfind(marker)
        if index >= 0:
            candidate = minimum + index + len(marker)
            if candidate > best:
                best = candidate
    if best > 0:
        return best
    # Fall back to a word boundary.
    space = text.rfind(" ", minimum, end)
    return space + 1 if space >= minimum else end


def chunk_page(
    text: str,
    *,
    page_number: int,
    chunk_size: int = 700,
    overlap: int = 100,
    first_index: int = 0,
) -> list[TextChunk]:
    """Split one page into overlapping chunks of about ``chunk_size`` characters."""
    if chunk_size < 100:
        raise ValueError("chunk_size must be at least 100 characters.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be non-negative and smaller than chunk_size.")

    page_text = normalize_page_text(text)
    chunks: list[TextChunk] = []
    if not page_text:
        return chunks
    if len(page_text) <= chunk_size:
        return [
            TextChunk(
                chunk_index=first_index,
                page_number=page_number,
                content=page_text,
                char_start=0,
                char_end=len(page_text),
            )
        ]

    start = 0
    index = first_index
    length = len(page_text)
    while start < length:
        end = min(start + chunk_size, length)
        if end < length:
            end = _find_break(
                page_text, start=start, end=end, minimum=start + int(chunk_size * 0.6)
            )
        content = page_text[start:end].strip()
        if content:
            chunks.append(
                TextChunk(
                    chunk_index=index,
                    page_number=page_number,
                    content=content,
                    char_start=start,
                    char_end=end,
                )
            )
            index += 1
        if end >= length:
            break
        next_start = max(end - overlap, start + 1)
        start = next_start
    return chunks


def chunk_document_pages(
    pages: list[str],
    *,
    chunk_size: int = 700,
    overlap: int = 100,
) -> list[TextChunk]:
    """Chunk every page. Page numbers start at 1 and are preserved per chunk."""
    chunks: list[TextChunk] = []
    for page_number, page_text in enumerate(pages, start=1):
        chunks.extend(
            chunk_page(
                page_text,
                page_number=page_number,
                chunk_size=chunk_size,
                overlap=overlap,
                first_index=len(chunks),
            )
        )
    return chunks
