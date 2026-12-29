"""Minimal local Ollama client for optional invoice field assistance."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.core.config import get_settings
from app.llm.concurrency import llm_slot

logger = logging.getLogger("procuremind.llm")


class LLMUnavailableError(Exception):
    """Ollama is not reachable or the configured model is not available."""


class LLMResponseError(Exception):
    """Ollama returned an unusable response."""


class OllamaClient:
    def __init__(self, *, base_url: str, model: str, timeout_seconds: int) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        try:
            response = httpx.get(f"{self.base_url}/api/tags", timeout=3.0)
            response.raise_for_status()
            models = [item.get("name", "") for item in response.json().get("models", [])]
        except Exception:
            return False
        return any(name == self.model or name.split(":")[0] == self.model for name in models)

    def _chat_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            # Thinking models (for example Qwen3) otherwise spend a long time on hidden reasoning.
            "think": False,
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 300},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            with llm_slot():
                response = httpx.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                    timeout=float(self.timeout_seconds),
                )
            response.raise_for_status()
        except Exception as exc:
            raise LLMUnavailableError(f"Ollama request failed: {exc}") from exc

        content = (response.json().get("message") or {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise LLMResponseError("Ollama returned an empty response.")
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise LLMResponseError("Ollama did not return valid JSON.") from exc
        if not isinstance(parsed, dict):
            raise LLMResponseError("Ollama did not return a JSON object.")
        return parsed

    def extract_invoice_fields(self, *, text: str, fields: list[str]) -> dict[str, Any]:
        """Ask the model to copy the requested fields from the invoice text.

        The caller must re-validate every returned value.
        """
        field_list = ", ".join(fields)
        system_prompt = (
            "You extract fields from invoice text. Copy values exactly as they appear. "
            "Return only a JSON object. Use null when a value is not present. "
            "Amounts must be plain decimal strings without currency symbols or thousands separators, "
            "for example \"1234.50\". Dates must use YYYY-MM-DD. Currency must be a 3-letter ISO code."
        )
        user_prompt = (
            f"Extract only these fields: {field_list}.\n"
            f"Return a JSON object with exactly these keys: {field_list}.\n\n"
            f"INVOICE TEXT:\n{text}"
        )
        return self._chat_json(system_prompt=system_prompt, user_prompt=user_prompt)


def get_llm_client() -> OllamaClient | None:
    settings = get_settings()
    if not settings.llm_enabled:
        return None
    return OllamaClient(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )
