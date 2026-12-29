"""Shared schema helpers and the documented error response shape."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_LENGTH = 128


def validate_password_strength(value: str) -> str:
    if len(value) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must be at least {PASSWORD_MIN_LENGTH} characters long.")
    if len(value) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"Password must be at most {PASSWORD_MAX_LENGTH} characters long.")
    if not any(char.isalpha() for char in value):
        raise ValueError("Password must contain at least one letter.")
    if not any(char.isdigit() for char in value):
        raise ValueError("Password must contain at least one digit.")
    return value


def strip_text(value: str) -> str:
    return value.strip()


class ErrorBody(BaseModel):
    code: str = Field(examples=["not_found"])
    message: str = Field(examples=["The requested resource was not found."])
    details: Any | None = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    """Standard error envelope used by every endpoint."""

    error: ErrorBody
