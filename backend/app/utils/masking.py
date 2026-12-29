"""Sensitive value masking helpers."""

from __future__ import annotations

import re


def mask_bank_account(value: str | None) -> str | None:
    """Return only the last four characters of an account number."""
    if not value:
        return None
    cleaned = re.sub(r"\s+", "", value)
    return "****" + cleaned[-4:] if len(cleaned) > 4 else "****"
