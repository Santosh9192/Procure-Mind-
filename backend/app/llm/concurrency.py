"""Shared concurrency guard for calls to the local LLM.

One Ollama server serves the whole application. Without a limit, concurrent
invoice extractions and agent runs can queue inside Ollama and hit client
timeouts. This module allows ``LLM_MAX_CONCURRENCY`` calls at a time and waits
for a free slot.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from app.core.config import get_settings


@lru_cache(maxsize=1)
def _semaphore() -> threading.BoundedSemaphore:
    return threading.BoundedSemaphore(get_settings().llm_max_concurrency)


@contextmanager
def llm_slot() -> Iterator[None]:
    """Block until an LLM slot is free, then release it on exit."""
    semaphore = _semaphore()
    semaphore.acquire()
    try:
        yield
    finally:
        semaphore.release()
