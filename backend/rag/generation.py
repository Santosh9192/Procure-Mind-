"""Answer generation through a local Ollama model (Qwen3 4B by default)."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.llm.concurrency import llm_slot
from rag.prompting import build_messages

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class KnowledgeLLMUnavailable(Exception):
    """Ollama is not reachable, or the answer model is not available."""


class KnowledgeLLMError(Exception):
    """Ollama returned an empty or unusable response."""


def is_answer_model_available(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    try:
        response = httpx.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=3.0)
        response.raise_for_status()
        models = [str(item.get("name", "")) for item in response.json().get("models", [])]
    except Exception:
        return False
    return any(
        name == settings.ollama_model or name.split(":")[0] == settings.ollama_model
        for name in models
    )


def _parse_json(content: str) -> dict[str, Any]:
    cleaned = _FENCE.sub("", content.strip())
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise KnowledgeLLMError("The local model did not return valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise KnowledgeLLMError("The local model did not return a JSON object.")
    return parsed


def generate_answer(
    *,
    question: str,
    context: str,
    sources: list[Any],
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Ask the local model for a grounded JSON answer.

    ``sources`` is passed for tracing and test doubles; the prompt only contains
    the context string.
    """
    settings = settings or get_settings()
    if not settings.rag_enabled or not settings.llm_enabled:
        raise KnowledgeLLMUnavailable("Local answer generation is disabled.")

    payload = {
        "model": settings.ollama_model,
        "stream": False,
        "format": "json",
        # Qwen3 otherwise spends the token budget on hidden reasoning.
        "think": False,
        "options": {
            "temperature": 0,
            "top_p": 0.9,
            "num_ctx": settings.rag_answer_num_ctx,
            "num_predict": settings.rag_answer_num_predict,
        },
        "messages": build_messages(question=question, context=context),
    }
    try:
        with llm_slot():
            response = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                json=payload,
                timeout=float(settings.rag_answer_timeout_seconds),
            )
        response.raise_for_status()
    except Exception as exc:
        raise KnowledgeLLMUnavailable(f"The local language model is unavailable: {exc}") from exc

    content = (response.json().get("message") or {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise KnowledgeLLMError("The local model returned an empty response.")
    return _parse_json(content)
