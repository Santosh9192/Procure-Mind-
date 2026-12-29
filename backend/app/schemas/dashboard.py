"""Dashboard aggregates. Every value comes from the caller's organization data."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models.enums import InvestigationStatus, Priority


class VendorSpend(BaseModel):
    vendor_id: uuid.UUID
    name: str
    total_amount: Decimal
    invoice_count: int
    status: str


class MonthPoint(BaseModel):
    month: str
    count: int
    amount: Decimal


class DistributionItem(BaseModel):
    key: str
    count: int


class RecentInvestigation(BaseModel):
    id: uuid.UUID
    title: str
    status: InvestigationStatus
    priority: Priority
    created_at: datetime
    risk_level: str | None = None


class DashboardSummary(BaseModel):
    invoice_count: int
    total_spend: Decimal
    invoices_last_30_days: int
    spend_last_30_days: Decimal
    open_alert_count: int
    vendor_count: int
    active_vendor_count: int
    investigation_count: int
    pending_review_count: int
    top_vendors: list[VendorSpend]
    spending_trend: list[MonthPoint]
    po_discrepancy_trend: list[MonthPoint]
    risk_category_distribution: list[DistributionItem]
    alert_severity_distribution: list[DistributionItem]
    recent_investigations: list[RecentInvestigation]
