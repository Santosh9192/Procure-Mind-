from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


class AuditLogRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_in_org(
        self,
        *,
        organization_id: uuid.UUID,
        limit: int,
        offset: int,
        action: str | None = None,
    ) -> tuple[list[AuditLog], int]:
        filters = [AuditLog.organization_id == organization_id]
        if action:
            filters.append(AuditLog.action == action)

        total = self.db.scalar(select(func.count()).select_from(AuditLog).where(*filters))
        rows = self.db.scalars(
            select(AuditLog)
            .where(*filters)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return list(rows), int(total or 0)

    def add(self, log: AuditLog) -> AuditLog:
        self.db.add(log)
        return log
