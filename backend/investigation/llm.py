"""Structured JSON completions from the local Ollama model, with hard timeouts."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.core.config import Settings, get_settings

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class InvestigationLLMUnavailable(Exception):
    """Ollama is down, the model is missing, or LLM use is disabled."""


class InvestigationLLMTimeout(Exception):
    """The local model did not answer within the configured timeout."""


class InvestigationLLMError(Exception):
    """The local model returned an empty or invalid JSON response."""


def is_available(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    if not settings.llm_enabled or not settings.agent_llm_enabled:
        return False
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


def complete_json(
    *,
    system_prompt: str,
    user_prompt: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    if not settings.llm_enabled or not settings.agent_llm_enabled:
        raise InvestigationLLMUnavailable("Local model use is disabled.")
    payload = {
        "model": settings.ollama_model,
        "stream": False,
        "format": "json",
        "think": False,
        "options": {
            "temperature": 0,
            "top_p": 0.9,
            "num_ctx": 4096,
            "num_predict": 500,
        },
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    try:
        response = httpx.post(
            f"{settings.ollama_base_url.rstrip('/')}/api/chat",
            json=payload,
            timeout=httpx.Timeout(float(settings.agent_llm_timeout_seconds)),
        )
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise InvestigationLLMTimeout("The local model timed out.") from exc
    except Exception as exc:
        raise InvestigationLLMUnavailable(f"The local model is unavailable: {exc}") from exc

    content = (response.json().get("message") or {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise InvestigationLLMError("The local model returned an empty response.")
    cleaned = _FENCE.sub("", content.strip())
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise InvestigationLLMError("The local model did not return valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise InvestigationLLMError("The local model did not return a JSON object.")
    return parsed
