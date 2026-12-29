"""Health check logic."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings

logger = logging.getLogger("procuremind.health")


@dataclass(frozen=True)
class ReadinessResult:
    healthy: bool
    status: str
    checks: dict[str, str] = field(default_factory=dict)
    version: str = ""
    environment: str = ""


def check_readiness(db: Session) -> ReadinessResult:
    settings = get_settings()
    try:
        db.execute(text("SELECT 1"))
        database_status = "ok"
    except SQLAlchemyError:
        logger.warning("health.database_unavailable", extra={"event": "health.database_unavailable"})
        database_status = "unavailable"

    healthy = database_status == "ok"
    return ReadinessResult(
        healthy=healthy,
        status="ok" if healthy else "unavailable",
        checks={"database": database_status},
        version=settings.app_version,
        environment=settings.environment,
    )
