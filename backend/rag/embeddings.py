"""Embedding providers for knowledge chunks and queries.

The production provider is Sentence Transformers with all-MiniLM-L6-v2 (384
dimensions, CPU). A deterministic hashing provider is used in tests so the model
files are not downloaded.
"""

from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings

_TOKEN = re.compile(r"[a-z0-9]+")


class EmbeddingError(Exception):
    """The embedding model is missing or cannot encode text."""


class Embedder(Protocol):
    name: str
    dimension: int

    def encode(self, texts: list[str]) -> list[list[float]]:
        ...


class SentenceTransformerEmbedder:
    """all-MiniLM-L6-v2 through Sentence Transformers. Loaded on first use only."""

    def __init__(self, model_name: str, *, device: str = "cpu", batch_size: int = 16) -> None:
        self.name = model_name
        self.device = device
        self.batch_size = batch_size
        self._model = None
        self._dimension: int | None = None

    def _load(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # pragma: no cover - environment guard
                raise EmbeddingError(
                    "Sentence Transformers is not installed. Run pip install sentence-transformers."
                ) from exc
            try:
                self._model = SentenceTransformer(self.name, device=self.device)
            except Exception as exc:
                raise EmbeddingError(f"The embedding model '{self.name}' could not be loaded: {exc}") from exc
            dimension_getter = getattr(
                self._model, "get_embedding_dimension", None
            ) or self._model.get_sentence_embedding_dimension
            self._dimension = int(dimension_getter())
        return self._model

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self._load()
        return int(self._dimension or 0)

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        try:
            vectors = model.encode(
                texts,
                batch_size=self.batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
                convert_to_numpy=True,
            )
        except Exception as exc:
            raise EmbeddingError(f"Embedding failed: {exc}") from exc
        return [[float(value) for value in row] for row in vectors]


class HashingEmbedder:
    """Deterministic bag-of-token embedder for tests. Not a semantic model."""

    def __init__(self, dimension: int = 256) -> None:
        self.dimension = dimension
        self.name = "hashing-test-embedder"

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in _TOKEN.findall(text.lower()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[bucket] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm > 0:
            vector = [value / norm for value in vector]
        return vector

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    settings = get_settings()
    return SentenceTransformerEmbedder(
        settings.embedding_model,
        device=settings.embedding_device,
        batch_size=settings.embedding_batch_size,
    )
