"""Environment-based application settings.

All configuration comes from environment variables or ``backend/.env``.
Environment variables take priority over the ``.env`` file.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env",),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "ProcureMind API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # Database
    database_url: str = "postgresql+psycopg://postgres@localhost:5433/procuremind"
    database_echo: bool = False
    database_pool_size: int = Field(default=5, ge=1, le=20)
    database_max_overflow: int = Field(default=5, ge=0, le=20)

    # Authentication
    jwt_secret_key: str = Field(min_length=32)
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)

    # HTTP
    cors_origins: str = "http://localhost:5173"
    max_request_size_mb: int = Field(default=25, ge=1, le=200)

    # Rate limiting (fixed window). Redis is optional: without it each worker
    # keeps its own counters.
    rate_limit_enabled: bool = True
    rate_limit_requests: int = Field(default=120, ge=1, le=10000)
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_auth_requests: int = Field(default=10, ge=1, le=1000)
    rate_limit_auth_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_redis_url: str = ""

    # Concurrency guards for the local LLM (one Ollama instance).
    llm_max_concurrency: int = Field(default=2, ge=1, le=16)

    # Logging
    log_level: str = "INFO"
    log_json: bool = True

    # File storage (local disk in this phase)
    storage_dir: str = "storage"
    max_upload_size_mb: int = Field(default=10, ge=1, le=50)
    max_pdf_pages: int = Field(default=30, ge=1, le=200)

    # OCR (Tesseract fallback for scanned documents)
    tesseract_cmd: str = ""
    ocr_dpi: int = Field(default=200, ge=100, le=400)
    ocr_min_text_chars: int = Field(default=40, ge=0)

    # Local LLM through Ollama. Optional: only used to fill ambiguous fields.
    llm_enabled: bool = True
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"
    llm_timeout_seconds: int = Field(default=60, ge=5, le=300)

    # Knowledge retrieval and grounded answering (Phase 5)
    rag_enabled: bool = True
    chroma_dir: str = "storage/chroma"
    rag_collection: str = "procurement_knowledge"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_device: str = "cpu"
    embedding_batch_size: int = Field(default=16, ge=1, le=64)
    rag_chunk_size: int = Field(default=700, ge=200, le=2000)
    rag_chunk_overlap: int = Field(default=100, ge=0, le=500)
    rag_top_k: int = Field(default=5, ge=1, le=10)
    rag_candidate_k: int = Field(default=15, ge=5, le=50)
    rag_min_relevance: float = Field(default=0.25, ge=0.0, le=1.0)
    rag_hybrid_alpha: float = Field(default=0.65, ge=0.0, le=1.0)
    rag_rerank_enabled: bool = True
    rag_max_excerpt_chars: int = Field(default=900, ge=200, le=2000)
    rag_max_context_chars: int = Field(default=4500, ge=1000, le=12000)
    rag_answer_timeout_seconds: int = Field(default=120, ge=10, le=600)
    rag_answer_num_predict: int = Field(default=400, ge=100, le=1000)
    rag_answer_num_ctx: int = Field(default=4096, ge=1024, le=8192)

    # Agentic investigation workflow (Phase 6)
    agent_llm_enabled: bool = True
    agent_llm_timeout_seconds: int = Field(default=90, ge=10, le=300)
    agent_max_steps: int = Field(default=20, ge=5, le=50)
    agent_max_findings: int = Field(default=30, ge=5, le=100)
    agent_retrieval_top_k: int = Field(default=3, ge=1, le=10)

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in _VALID_LOG_LEVELS:
            raise ValueError(f"log_level must be one of {sorted(_VALID_LOG_LEVELS)}")
        return level

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_prefix(cls, value: str) -> str:
        prefix = value.strip()
        if not prefix.startswith("/") or prefix.endswith("/"):
            raise ValueError("api_v1_prefix must start with '/' and must not end with '/'")
        return prefix

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def storage_path(self) -> Path:
        """Absolute storage directory. Relative paths are resolved from backend/."""
        path = Path(self.storage_dir)
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[2] / path
        return path

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def chroma_path(self) -> Path:
        """Absolute ChromaDB directory. Relative paths are resolved from backend/."""
        path = Path(self.chroma_dir)
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[2] / path
        return path


    def production_problems(self) -> list[str]:
        """Configuration that is unsafe in production. Empty list means OK."""
        if not self.is_production:
            return []
        problems: list[str] = []
        if self.debug:
            problems.append("DEBUG must be false in production.")
        secret = self.jwt_secret_key.lower()
        if "replace" in secret or "change" in secret or "secret" in secret:
            problems.append("JWT_SECRET_KEY looks like a placeholder. Generate a random value.")
        if "*" in self.cors_origins_list:
            problems.append("CORS_ORIGINS must list explicit origins in production.")
        if not self.log_json:
            problems.append("LOG_JSON should be true in production for structured logging.")
        if not self.rate_limit_enabled:
            problems.append("RATE_LIMIT_ENABLED must be true in production.")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
