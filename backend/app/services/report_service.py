"""Read-only listing of investigation reports."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.enums import ReportStatus
from app.models.report import Report


def list_reports(
    db: Session,
    *,
    organization_id: uuid.UUID,
    status: ReportStatus | None,
    limit: int,
    offset: int,
) -> tuple[list[Report], int]:
    filters = [Report.organization_id == organization_id]
    if status is not None:
        filters.append(Report.status == status)
    total = db.scalar(select(func.count()).select_from(Report).where(*filters)) or 0
    rows = db.scalars(
        select(Report)
        .where(*filters)
        .order_by(Report.created_at.desc(), Report.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def get_report(db: Session, *, organization_id: uuid.UUID, report_id: uuid.UUID) -> Report:
    report = db.scalar(
        select(Report).where(
            Report.id == report_id, Report.organization_id == organization_id
        )
    )
    if report is None:
        raise NotFoundError("Report not found.", code="report_not_found")
    return report
