"""Tenant-scoped dashboard aggregates computed from PostgreSQL."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import AlertStatus, InvestigationStatus, MatchStatus, VendorStatus
from app.models.investigation import Investigation
from app.models.invoice import Invoice
from app.models.risk_alert import RiskAlert
from app.models.vendor import Vendor
from app.schemas.dashboard import (
    DashboardSummary,
    DistributionItem,
    MonthPoint,
    RecentInvestigation,
    VendorSpend,
)
from app.services.investigation_service import latest_run


def _month_key(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def _last_months(count: int = 6) -> list[str]:
    today = datetime.now(timezone.utc).date()
    months: list[str] = []
    year, month = today.year, today.month
    for _ in range(count):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(months))


def summary(db: Session, *, organization_id: uuid.UUID) -> DashboardSummary:
    today = datetime.now(timezone.utc).date()
    since_30 = today - timedelta(days=30)
    month_keys = _last_months(6)
    first_month = month_keys[0] + "-01"

    invoice_count = db.scalar(
        select(func.count()).select_from(Invoice).where(Invoice.organization_id == organization_id)
    ) or 0
    total_spend = db.scalar(
        select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
            Invoice.organization_id == organization_id
        )
    ) or Decimal("0")
    recent_invoices = db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.organization_id == organization_id,
            Invoice.invoice_date >= since_30,
        )
    ) or 0
    recent_spend = db.scalar(
        select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
            Invoice.organization_id == organization_id,
            Invoice.invoice_date >= since_30,
        )
    ) or Decimal("0")
    open_alerts = db.scalar(
        select(func.count()).select_from(RiskAlert).where(
            RiskAlert.organization_id == organization_id,
            RiskAlert.status == AlertStatus.OPEN,
        )
    ) or 0
    vendor_count = db.scalar(
        select(func.count()).select_from(Vendor).where(Vendor.organization_id == organization_id)
    ) or 0
    active_vendors = db.scalar(
        select(func.count()).select_from(Vendor).where(
            Vendor.organization_id == organization_id, Vendor.status == VendorStatus.ACTIVE
        )
    ) or 0
    investigation_count = db.scalar(
        select(func.count()).select_from(Investigation).where(
            Investigation.organization_id == organization_id
        )
    ) or 0
    pending_review = db.scalar(
        select(func.count()).select_from(Investigation).where(
            Investigation.organization_id == organization_id,
            Investigation.status == InvestigationStatus.PENDING_APPROVAL,
        )
    ) or 0

    vendor_rows = db.execute(
        select(
            Vendor.id,
            Vendor.name,
            Vendor.status,
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.total_amount), 0),
        )
        .join(Invoice, Invoice.vendor_id == Vendor.id)
        .where(Vendor.organization_id == organization_id)
        .group_by(Vendor.id, Vendor.name, Vendor.status)
        .order_by(func.coalesce(func.sum(Invoice.total_amount), 0).desc())
        .limit(5)
    ).all()
    top_vendors = [
        VendorSpend(
            vendor_id=row[0],
            name=row[1],
            status=str(row[2]),
            invoice_count=int(row[3]),
            total_amount=Decimal(str(row[4])),
        )
        for row in vendor_rows
    ]

    month_expr = func.to_char(func.date_trunc("month", Invoice.invoice_date), "YYYY-MM")
    spend_rows = db.execute(
        select(
            month_expr,
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.total_amount), 0),
        )
        .where(
            Invoice.organization_id == organization_id,
            Invoice.invoice_date >= date.fromisoformat(first_month),
        )
        .group_by(month_expr)
    ).all()
    spend_map = {row[0]: (int(row[1]), Decimal(str(row[2]))) for row in spend_rows}

    discrepancy_rows = db.execute(
        select(
            month_expr,
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.total_amount), 0),
        )
        .where(
            Invoice.organization_id == organization_id,
            Invoice.invoice_date >= date.fromisoformat(first_month),
            Invoice.match_status.in_([MatchStatus.MISMATCHED, MatchStatus.UNMATCHED]),
        )
        .group_by(month_expr)
    ).all()
    discrepancy_map = {row[0]: (int(row[1]), Decimal(str(row[2]))) for row in discrepancy_rows}

    category_rows = db.execute(
        select(RiskAlert.category, func.count(RiskAlert.id))
        .where(RiskAlert.organization_id == organization_id)
        .group_by(RiskAlert.category)
        .order_by(func.count(RiskAlert.id).desc())
    ).all()
    severity_rows = db.execute(
        select(RiskAlert.severity, func.count(RiskAlert.id))
        .where(RiskAlert.organization_id == organization_id)
        .group_by(RiskAlert.severity)
    ).all()

    recent = db.scalars(
        select(Investigation)
        .where(Investigation.organization_id == organization_id)
        .order_by(Investigation.created_at.desc())
        .limit(5)
    ).all()
    recent_investigations: list[RecentInvestigation] = []
    for investigation in recent:
        run = latest_run(db, investigation_id=investigation.id)
        risk_level = None
        if run is not None and run.state:
            risk_level = (run.state.get("recommendation") or {}).get("risk_level")
        recent_investigations.append(
            RecentInvestigation(
                id=investigation.id,
                title=investigation.title,
                status=investigation.status,
                priority=investigation.priority,
                created_at=investigation.created_at,
                risk_level=risk_level,
            )
        )

    return DashboardSummary(
        invoice_count=int(invoice_count),
        total_spend=Decimal(str(total_spend)),
        invoices_last_30_days=int(recent_invoices),
        spend_last_30_days=Decimal(str(recent_spend)),
        open_alert_count=int(open_alerts),
        vendor_count=int(vendor_count),
        active_vendor_count=int(active_vendors),
        investigation_count=int(investigation_count),
        pending_review_count=int(pending_review),
        top_vendors=top_vendors,
        spending_trend=[
            MonthPoint(
                month=key,
                count=spend_map.get(key, (0, Decimal("0")))[0],
                amount=spend_map.get(key, (0, Decimal("0")))[1],
            )
            for key in month_keys
        ],
        po_discrepancy_trend=[
            MonthPoint(
                month=key,
                count=discrepancy_map.get(key, (0, Decimal("0")))[0],
                amount=discrepancy_map.get(key, (0, Decimal("0")))[1],
            )
            for key in month_keys
        ],
        risk_category_distribution=[
            DistributionItem(key=str(row[0]), count=int(row[1])) for row in category_rows
        ],
        alert_severity_distribution=[
            DistributionItem(key=str(row[0]), count=int(row[1])) for row in severity_rows
        ],
        recent_investigations=recent_investigations,
    )
