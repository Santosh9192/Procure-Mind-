from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import AlertCategory, AlertSeverity, AlertStatus


class RiskAlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    rule_id: str
    category: AlertCategory
    title: str
    explanation: str | None = Field(validation_alias="description", serialization_alias="explanation")
    severity: AlertSeverity
    score: Decimal | None
    status: AlertStatus
    observed_value: str | None
    expected_value: str | None
    difference: str | None
    evidence: list[dict[str, Any]]
    invoice_id: uuid.UUID | None
    transaction_id: uuid.UUID | None
    vendor_id: uuid.UUID | None
    assigned_to_user_id: uuid.UUID | None
    resolved_by_user_id: uuid.UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RiskAlertListResponse(BaseModel):
    items: list[RiskAlertRead]
    total: int
    limit: int
    offset: int


class AlertStatusUpdateRequest(BaseModel):
    status: AlertStatus
    note: str | None = Field(default=None, max_length=1000)


class RuleRead(BaseModel):
    rule_id: str
    category: AlertCategory
    title: str
    description: str
    enabled: bool
    severity: AlertSeverity
    parameters: dict[str, Any]
    default_severity: AlertSeverity
    default_parameters: dict[str, Any]
    configured: bool

    @staticmethod
    def _serialize(parameters: dict[str, Any]) -> dict[str, Any]:
        return {
            name: str(value) if isinstance(value, Decimal) else value
            for name, value in parameters.items()
        }

    @classmethod
    def from_effective(cls, rule: Any) -> "RuleRead":
        return cls(
            rule_id=rule.rule_id,
            category=rule.category,
            title=rule.title,
            description=rule.description,
            enabled=rule.enabled,
            severity=rule.severity,
            parameters=cls._serialize(rule.parameters),
            default_severity=rule.default_severity,
            default_parameters=cls._serialize(rule.default_parameters),
            configured=rule.configured,
        )


class RuleListResponse(BaseModel):
    items: list[RuleRead]


class RuleUpdateRequest(BaseModel):
    enabled: bool | None = None
    severity: AlertSeverity | None = Field(
        default=None, description="Set a severity override. Use null to return to the default severity."
    )
    parameters: dict[str, Any] | None = Field(
        default=None, description="Replace the rule parameters. Use null to return to the defaults."
    )

    @model_validator(mode="after")
    def _validate_update(self) -> "RuleUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        if "enabled" in self.model_fields_set and self.enabled is None:
            raise ValueError("Field 'enabled' cannot be null.")
        return self
