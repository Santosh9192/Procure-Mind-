"""Liveness and readiness probes. No authentication required."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.common import ErrorResponse
from app.services import health_service

router = APIRouter()


class HealthStatus(BaseModel):
    status: Literal["ok"]


class ReadinessStatus(BaseModel):
    status: Literal["ok", "unavailable"]
    checks: dict[str, str]
    version: str
    environment: str


@router.get("/live", response_model=HealthStatus, summary="Liveness probe")
def liveness() -> HealthStatus:
    return HealthStatus(status="ok")


@router.get(
    "/ready",
    response_model=ReadinessStatus,
    summary="Readiness probe (checks the database)",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessStatus}},
)
def readiness(response: Response, db: Session = Depends(get_db)) -> ReadinessStatus:
    result = health_service.check_readiness(db)
    if not result.healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessStatus(
        status=result.status,
        checks=result.checks,
        version=result.version,
        environment=result.environment,
    )


__all__ = ["router", "ErrorResponse"]
