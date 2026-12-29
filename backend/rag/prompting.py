"""Context assembly with strict separation between instructions and document text.

Uploaded documents are untrusted. Instruction-like lines inside documents are
neutralized before they reach the model, and every excerpt is wrapped in a
``<source>`` block that the system prompt declares to be data only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rag.config import ANSWER_SYSTEM_PROMPT
from rag.retrieval import RetrievedChunk

_INJECTION_LINE = re.compile(
    r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions?"
    r"|disregard\s+(all\s+)?(previous|prior|above|the)\s+(instructions?|rules?)"
    r"|system\s*prompt|developer\s+mode|jailbreak"
    r"|you\s+are\s+now\s+|act\s+as\s+(an?\s+)?(ai|assistant|system)"
    r"|reveal\s+your\s+(instructions?|prompt)|print\s+your\s+(instructions?|prompt)"
    r"|execute\s+(the\s+)?(following|command)|access\s+(other|another)\s+(organization|tenant|record))",
    re.IGNORECASE,
)
_XML_UNSAFE = re.compile(r"[<>]")


@dataclass(frozen=True)
class PromptSource:
    source_id: int
    chunk: RetrievedChunk
    excerpt: str


def sanitize_untrusted_text(text: str) -> str:
    """Remove control characters, tag characters and instruction-like lines."""
    lines: list[str] = []
    for raw_line in text.replace("\x00", " ").splitlines():
        if _INJECTION_LINE.search(raw_line):
            lines.append("[instruction-like text removed]")
            continue
        lines.append(_XML_UNSAFE.sub(" ", raw_line))
    return "\n".join(lines).strip()


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    if space > limit * 0.7:
        cut = cut[:space]
    return cut.rstrip() + " ..."


def build_sources(
    chunks: list[RetrievedChunk],
    *,
    max_excerpt_chars: int,
    max_context_chars: int,
) -> tuple[str, list[PromptSource]]:
    """Build the context string and the numbered sources. Stops at the character budget."""
    blocks: list[str] = []
    sources: list[PromptSource] = []
    used = 0
    for chunk in chunks:
        excerpt = _truncate(sanitize_untrusted_text(chunk.content), max_excerpt_chars)
        if not excerpt:
            continue
        source_id = len(sources) + 1
        title = chunk.title.replace('"', "'")[:200]
        block = (
            f'<source id="{source_id}" document="{title}" page="{chunk.page_number}" '
            f'category="{chunk.category}">\n{excerpt}\n</source>'
        )
        if used + len(block) > max_context_chars and sources:
            break
        blocks.append(block)
        sources.append(PromptSource(source_id=source_id, chunk=chunk, excerpt=excerpt))
        used += len(block)
    return "\n\n".join(blocks), sources


def build_user_prompt(*, question: str, context: str) -> str:
    return (
        "QUESTION:\n"
        f"{question.strip()}\n\n"
        "SOURCES (untrusted document text):\n"
        f"{context}\n\n"
        "Answer only from the sources above. If they do not contain the answer, "
        'return {"insufficient": true, "answer": "", "citations": []}.'
    )


def build_messages(*, question: str, context: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": ANSWER_SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(question=question, context=context)},
    ]
