"""Pydantic validation for every structured model output in the workflow."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from investigation.state import Finding

ALLOWED_ACTIONS: tuple[str, ...] = (
    "hold_invoice",
    "request_supporting_documents",
    "escalate_to_manager",
    "review_vendor_master",
    "no_action",
)
_RISK_LEVELS = ("low", "medium", "high", "critical")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_FINDING_ID = re.compile(r"\bF-\d{1,3}\b")
# Example text from the prompt that a local model sometimes copies as its answer.
_PLACEHOLDER_SUMMARIES = frozenset({"short factual summary", "short factual summary."})


class SynthesisOutput(BaseModel):
    summary: str = Field(min_length=20, max_length=2000)
    finding_ids: list[str] = Field(min_length=1, max_length=50)
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


class RecommendedAction(BaseModel):
    action: Literal[
        "hold_invoice",
        "request_supporting_documents",
        "escalate_to_manager",
        "review_vendor_master",
        "no_action",
    ]
    reason: str = Field(min_length=10, max_length=600)
    finding_ids: list[str] = Field(default_factory=list, max_length=20)


class RecommendationOutput(BaseModel):
    recommendation: str = Field(min_length=20, max_length=2000)
    risk_level: Literal["low", "medium", "high", "critical"]
    actions: list[RecommendedAction] = Field(min_length=1, max_length=5)
    requires_human_approval: bool = True


def _numbers(text: str) -> set[str]:
    without_ids = _FINDING_ID.sub(" ", text)
    return {
        match.group(0).replace(",", "").rstrip(".")
        for match in _NUMBER.finditer(without_ids)
        if match.group(0).replace(",", "").rstrip(".") not in {"", "."}
    }


def validate_synthesis(
    payload: dict[str, Any], findings: list[Finding]
) -> tuple[SynthesisOutput | None, str | None]:
    try:
        parsed = SynthesisOutput.model_validate(payload)
    except ValidationError as exc:
        return None, f"invalid_synthesis_schema: {exc.error_count()} error(s)"

    if parsed.summary.strip().lower() in _PLACEHOLDER_SUMMARIES:
        return None, "placeholder_summary"

    known_ids = {finding["finding_id"] for finding in findings}
    unknown = [value for value in parsed.finding_ids if value not in known_ids]
    if unknown:
        return None, f"unknown_finding_ids: {', '.join(unknown[:5])}"
    if not parsed.finding_ids:
        return None, "no_finding_ids"

    finding_text = " ".join(
        f"{finding['title']} {finding['detail']}" for finding in findings
    )
    unsupported = sorted(_numbers(parsed.summary) - _numbers(finding_text))
    if unsupported:
        return None, f"unsupported_numbers: {', '.join(unsupported[:5])}"
    return parsed, None


def validate_recommendation(
    payload: dict[str, Any], findings: list[Finding]
) -> tuple[RecommendationOutput | None, str | None]:
    try:
        parsed = RecommendationOutput.model_validate(payload)
    except ValidationError as exc:
        return None, f"invalid_recommendation_schema: {exc.error_count()} error(s)"

    known_ids = {finding["finding_id"] for finding in findings}
    for action in parsed.actions:
        unknown = [value for value in action.finding_ids if value not in known_ids]
        if unknown:
            return None, f"unknown_action_finding_ids: {', '.join(unknown[:5])}"
    if not parsed.requires_human_approval:
        return None, "human_approval_required_must_be_true"
    if any(action.action == "no_action" for action in parsed.actions) and len(parsed.actions) > 1:
        return None, "no_action_must_be_alone"
    if parsed.risk_level not in _RISK_LEVELS:
        return None, "invalid_risk_level"
    return parsed, None


def summary_numbers_supported(text: str, source_text: str) -> bool:
    """Utility used by tests: every number in text must exist in source_text."""
    return _numbers(text) <= _numbers(source_text)
