"""Audit trail service."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.repositories.audit_log_repository import AuditLogRepository


@dataclass(frozen=True)
class AuditContext:
    """Request facts stored with each audit entry."""

    ip_address: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


def record(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    description: str | None = None,
    metadata: dict[str, Any] | None = None,
    context: AuditContext | None = None,
) -> AuditLog:
    """Add an audit entry to the current transaction (caller commits)."""
    log = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        description=description,
        log_metadata=metadata or {},
        ip_address=context.ip_address if context else None,
        user_agent=context.user_agent if context else None,
        request_id=context.request_id if context else None,
    )
    return AuditLogRepository(db).add(log)


def list_logs(
    db: Session,
    *,
    organization_id: uuid.UUID,
    limit: int,
    offset: int,
    action: str | None = None,
) -> tuple[list[AuditLog], int]:
    return AuditLogRepository(db).list_in_org(
        organization_id=organization_id, limit=limit, offset=offset, action=action
    )
