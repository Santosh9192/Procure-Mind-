"""Deterministic risk rule registry and per-organization rule configuration."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, UnprocessableError
from app.models.enums import AlertCategory, AlertSeverity
from app.models.risk_rule import RiskRuleConfig
from app.schemas.risk import RuleUpdateRequest
from app.services import audit_service
from app.services.audit_service import AuditContext


@dataclass(frozen=True)
class ParameterSpec:
    kind: Literal["decimal", "int"]
    default: Decimal | int
    minimum: Decimal | int | None = None
    maximum: Decimal | int | None = None
    description: str = ""


@dataclass(frozen=True)
class RuleDefinition:
    rule_id: str
    category: AlertCategory
    title: str
    description: str
    default_severity: AlertSeverity
    parameters: dict[str, ParameterSpec] = field(default_factory=dict)


@dataclass(frozen=True)
class EffectiveRule:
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


def _pct(default: str, description: str) -> ParameterSpec:
    return ParameterSpec("decimal", Decimal(default), Decimal("0"), Decimal("100"), description)


def _amount_tol(default: str = "0.01") -> ParameterSpec:
    return ParameterSpec("decimal", Decimal(default), Decimal("0"), Decimal("1000000"), "Allowed absolute difference.")


RULES: dict[str, RuleDefinition] = {
    definition.rule_id: definition
    for definition in [
        RuleDefinition(
            "INV_ARITHMETIC_TOTAL",
            AlertCategory.INTERNAL_VALIDATION,
            "Subtotal plus tax does not equal total",
            "The invoice total differs from subtotal plus tax beyond the allowed tolerance.",
            AlertSeverity.HIGH,
            {"amount_tolerance": _amount_tol()},
        ),
        RuleDefinition(
            "INV_LINE_SUM_MISMATCH",
            AlertCategory.INTERNAL_VALIDATION,
            "Line items do not add up to the subtotal",
            "The sum of invoice line totals differs from the invoice subtotal.",
            AlertSeverity.HIGH,
            {"amount_tolerance": _amount_tol()},
        ),
        RuleDefinition(
            "INV_LINE_CALC_MISMATCH",
            AlertCategory.INTERNAL_VALIDATION,
            "Line total does not equal quantity times unit price",
            "One invoice line has a line total that differs from quantity times unit price.",
            AlertSeverity.MEDIUM,
            {"amount_tolerance": _amount_tol()},
        ),
        RuleDefinition(
            "INV_DATE_INVALID",
            AlertCategory.INTERNAL_VALIDATION,
            "Invoice date or due date is invalid",
            "The invoice date is outside the accepted range or the due date is before the invoice date.",
            AlertSeverity.MEDIUM,
            {
                "min_year": ParameterSpec("int", 2000, 1990, 2100, "Earliest accepted invoice year."),
                "max_future_days": ParameterSpec("int", 1, 0, 3650, "Accepted days in the future."),
            },
        ),
        RuleDefinition(
            "INV_MISSING_PO",
            AlertCategory.PROCUREMENT,
            "No purchase order found for invoice",
            "The invoice does not reference a purchase order, or the referenced purchase order does not exist.",
            AlertSeverity.MEDIUM,
        ),
        RuleDefinition(
            "PO_VENDOR_MISMATCH",
            AlertCategory.VENDOR,
            "Invoice vendor does not match purchase order vendor",
            "The invoice was issued by a different vendor than the vendor on the linked purchase order.",
            AlertSeverity.CRITICAL,
        ),
        RuleDefinition(
            "VENDOR_TAX_ID_MISMATCH",
            AlertCategory.VENDOR,
            "Invoice tax ID does not match vendor master",
            "The vendor tax ID printed on the invoice differs from the vendor master record.",
            AlertSeverity.HIGH,
        ),
        RuleDefinition(
            "VENDOR_NAME_MISMATCH",
            AlertCategory.VENDOR,
            "Invoice vendor name differs from vendor master",
            "The vendor name printed on the invoice is not similar enough to the vendor master name.",
            AlertSeverity.MEDIUM,
            {"min_similarity": ParameterSpec("int", 85, 0, 100, "Minimum name similarity (0-100).")},
        ),
        RuleDefinition(
            "VENDOR_PROFILE_RECENTLY_CHANGED",
            AlertCategory.VENDOR_PROFILE,
            "Vendor profile changed shortly before the invoice",
            "A vendor master field (for example bank details) changed within the configured window before the invoice was processed.",
            AlertSeverity.HIGH,
            {"window_days": ParameterSpec("int", 30, 0, 3650, "Look-back window in days.")},
        ),
        RuleDefinition(
            "PO_LINE_UNMATCHED",
            AlertCategory.MATCHING,
            "Invoice line has no matching purchase order line",
            "An invoice line item does not match any line on the purchase order.",
            AlertSeverity.MEDIUM,
            {"min_description_similarity": ParameterSpec("int", 70, 0, 100, "Minimum description similarity (0-100).")},
        ),
        RuleDefinition(
            "PO_QUANTITY_EXCEEDED",
            AlertCategory.MATCHING,
            "Invoice quantity exceeds ordered quantity",
            "The invoiced quantity on a line is greater than the quantity ordered on the purchase order line.",
            AlertSeverity.HIGH,
            {"quantity_tolerance_pct": _pct("0", "Allowed quantity overage in percent.")},
        ),
        RuleDefinition(
            "PO_UNIT_PRICE_VARIANCE",
            AlertCategory.MATCHING,
            "Invoice unit price differs from purchase order unit price",
            "The invoiced unit price differs from the purchase order unit price beyond the allowed tolerance.",
            AlertSeverity.MEDIUM,
            {
                "price_tolerance_pct": _pct("2", "Allowed unit price difference in percent."),
                "amount_tolerance": _amount_tol(),
            },
        ),
        RuleDefinition(
            "PO_AMOUNT_EXCEEDED",
            AlertCategory.MATCHING,
            "Invoice amount exceeds remaining purchase order amount",
            "The invoice total is greater than the purchase order total minus the totals of other invoices for the same purchase order.",
            AlertSeverity.HIGH,
            {"amount_tolerance": _amount_tol()},
        ),
        RuleDefinition(
            "INV_DUPLICATE_NUMBER_EXACT",
            AlertCategory.DUPLICATE,
            "Duplicate invoice number for the same vendor",
            "Another invoice from the same vendor has the same invoice number.",
            AlertSeverity.HIGH,
        ),
        RuleDefinition(
            "INV_DUPLICATE_NUMBER_FUZZY",
            AlertCategory.DUPLICATE,
            "Invoice number is very similar to another invoice",
            "Another invoice from the same vendor with a similar amount has a very similar invoice number.",
            AlertSeverity.HIGH,
            {
                "min_similarity": ParameterSpec("int", 90, 0, 100, "Minimum invoice number similarity (0-100)."),
                "amount_tolerance_pct": _pct("1", "Allowed total difference in percent."),
            },
        ),
        RuleDefinition(
            "INV_DUPLICATE_DOCUMENT",
            AlertCategory.DUPLICATE,
            "Document file is already used by another invoice",
            "Another invoice was created from a file with the same SHA-256 hash.",
            AlertSeverity.CRITICAL,
        ),
    ]
}


def _invalid_parameter(rule_id: str, name: str, message: str) -> UnprocessableError:
    return UnprocessableError(
        f"Invalid value for parameter '{name}' of rule {rule_id}: {message}",
        code="invalid_rule_parameter",
        details={"rule_id": rule_id, "parameter": name},
    )


def _convert_parameter(definition: RuleDefinition, name: str, value: Any) -> Decimal | int:
    spec = definition.parameters[name]
    if spec.kind == "decimal":
        if isinstance(value, bool) or value is None:
            raise _invalid_parameter(definition.rule_id, name, "a decimal number is required.")
        if isinstance(value, Decimal):
            number = value
        elif isinstance(value, int):
            number = Decimal(value)
        elif isinstance(value, float):
            number = Decimal(str(value))
        elif isinstance(value, str) and re.fullmatch(r"\d+(?:\.\d+)?", value.strip()):
            number = Decimal(value.strip())
        else:
            raise _invalid_parameter(definition.rule_id, name, "a decimal number is required.")
        if not number.is_finite():
            raise _invalid_parameter(definition.rule_id, name, "a finite number is required.")
        if spec.minimum is not None and number < spec.minimum:
            raise _invalid_parameter(definition.rule_id, name, f"must be >= {spec.minimum}.")
        if spec.maximum is not None and number > spec.maximum:
            raise _invalid_parameter(definition.rule_id, name, f"must be <= {spec.maximum}.")
        return number
    # int
    if isinstance(value, bool) or value is None:
        raise _invalid_parameter(definition.rule_id, name, "an integer is required.")
    if isinstance(value, int):
        number_int = value
    elif isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        number_int = int(value.strip())
    else:
        raise _invalid_parameter(definition.rule_id, name, "an integer is required.")
    if spec.minimum is not None and number_int < spec.minimum:
        raise _invalid_parameter(definition.rule_id, name, f"must be >= {spec.minimum}.")
    if spec.maximum is not None and number_int > spec.maximum:
        raise _invalid_parameter(definition.rule_id, name, f"must be <= {spec.maximum}.")
    return number_int


def default_parameters(definition: RuleDefinition) -> dict[str, Any]:
    return {name: spec.default for name, spec in definition.parameters.items()}


def serialize_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    return {
        name: str(value) if isinstance(value, Decimal) else value
        for name, value in parameters.items()
    }


def _build_effective(definition: RuleDefinition, config: RiskRuleConfig | None) -> EffectiveRule:
    defaults = default_parameters(definition)
    overrides: dict[str, Any] = {}
    if config is not None:
        for name, raw in (config.parameters or {}).items():
            spec = definition.parameters.get(name)
            if spec is None:
                continue
            try:
                overrides[name] = _convert_parameter(definition, name, raw)
            except UnprocessableError:
                continue
    parameters = {**defaults, **overrides}
    return EffectiveRule(
        rule_id=definition.rule_id,
        category=definition.category,
        title=definition.title,
        description=definition.description,
        enabled=config.enabled if config is not None else True,
        severity=config.severity if (config is not None and config.severity is not None) else definition.default_severity,
        parameters=parameters,
        default_severity=definition.default_severity,
        default_parameters=defaults,
        configured=config is not None,
    )


def _configs_by_rule(db: Session, organization_id: uuid.UUID) -> dict[str, RiskRuleConfig]:
    rows = db.scalars(
        select(RiskRuleConfig).where(RiskRuleConfig.organization_id == organization_id)
    ).all()
    return {row.rule_id: row for row in rows}


def get_effective_rules(db: Session, organization_id: uuid.UUID) -> dict[str, EffectiveRule]:
    configs = _configs_by_rule(db, organization_id)
    return {
        rule_id: _build_effective(definition, configs.get(rule_id))
        for rule_id, definition in RULES.items()
    }


def list_rules(db: Session, organization_id: uuid.UUID) -> list[EffectiveRule]:
    return list(get_effective_rules(db, organization_id).values())


def get_rule(db: Session, organization_id: uuid.UUID, rule_id: str) -> EffectiveRule:
    definition = RULES.get(rule_id)
    if definition is None:
        raise NotFoundError("Risk rule not found.", code="rule_not_found")
    configs = _configs_by_rule(db, organization_id)
    return _build_effective(definition, configs.get(rule_id))


def update_rule(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: Any,
    rule_id: str,
    payload: RuleUpdateRequest,
    context: AuditContext,
) -> EffectiveRule:
    definition = RULES.get(rule_id)
    if definition is None:
        raise NotFoundError("Risk rule not found.", code="rule_not_found")

    config = db.scalar(
        select(RiskRuleConfig).where(
            RiskRuleConfig.organization_id == organization_id,
            RiskRuleConfig.rule_id == rule_id,
        )
    )
    if config is None:
        # Keep the new object detached until every value is validated, so a
        # rejected request cannot leave a pending row in the session.
        config = RiskRuleConfig(
            organization_id=organization_id, rule_id=rule_id, enabled=True, parameters={}
        )

    changes: dict[str, Any] = {}
    provided = payload.model_fields_set

    if "enabled" in provided and payload.enabled is not None and payload.enabled != config.enabled:
        changes["enabled"] = {"from": config.enabled, "to": payload.enabled}
        config.enabled = payload.enabled

    if "severity" in provided:
        new_severity = payload.severity  # None clears the override
        if new_severity != config.severity:
            changes["severity"] = {
                "from": str(config.severity) if config.severity else None,
                "to": str(new_severity) if new_severity else None,
            }
            config.severity = new_severity

    if "parameters" in provided:
        if payload.parameters is None:
            validated: dict[str, Any] = {}
        else:
            validated = {}
            for name, raw_value in payload.parameters.items():
                if name not in definition.parameters:
                    raise UnprocessableError(
                        f"Unknown parameter '{name}' for rule {rule_id}.",
                        code="unknown_rule_parameter",
                        details={
                            "rule_id": rule_id,
                            "parameter": name,
                            "allowed_parameters": sorted(definition.parameters),
                        },
                    )
                converted = _convert_parameter(definition, name, raw_value)
                validated[name] = str(converted) if isinstance(converted, Decimal) else int(converted)
        if validated != (config.parameters or {}):
            changes["parameters"] = {"from": config.parameters or {}, "to": validated}
            config.parameters = validated

    if config not in db:
        db.add(config)
    config.updated_by_user_id = actor.id
    if changes:
        audit_service.record(
            db,
            organization_id=organization_id,
            actor_user_id=actor.id,
            action="risk_rule.updated",
            entity_type="risk_rule",
            entity_id=None,
            description=f"Risk rule {rule_id} was updated.",
            metadata={"rule_id": rule_id, "changes": changes},
            context=context,
        )
    db.commit()
    return _build_effective(definition, config)
