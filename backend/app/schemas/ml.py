"""Request/response schemas for ML inference, risk analysis and model info."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class TransactionScoreRequest(BaseModel):
    """A transaction together with the vendor history values a caller already has."""

    vendor_id: str = Field(min_length=1, max_length=64, description="Business vendor key, for grouping only.")
    transaction_id: str | None = Field(default=None, max_length=64)
    invoice_date: date | None = None
    amount: Decimal = Field(gt=0, description="Invoice total.")
    po_amount: Decimal | None = Field(default=None, ge=0)
    invoice_quantity: Decimal | None = Field(default=None, gt=0)
    po_quantity: Decimal | None = Field(default=None, gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    po_unit_price: Decimal | None = Field(default=None, ge=0)
    duplicate_number_flag: bool = False
    duplicate_document_flag: bool = False
    vendor_profile_change_flag: bool = False
    vendor_profile_change_days_ago: int | None = Field(default=None, ge=0)
    vendor_tenure_days: int | None = Field(default=None, ge=0)
    vendor_mean_amount: Decimal | None = Field(default=None, gt=0)
    vendor_median_amount: Decimal | None = Field(default=None, gt=0)
    vendor_std_amount: Decimal | None = Field(default=None, ge=0)
    vendor_max_amount: Decimal | None = Field(default=None, gt=0)
    previous_invoice_amount: Decimal | None = Field(default=None, gt=0)
    vendor_prior_invoice_count: int = Field(default=0, ge=0)
    vendor_transaction_count_30d: int = Field(default=0, ge=0)
    vendor_amount_30d: Decimal = Field(default=Decimal("0"), ge=0)
    vendor_amount_7d: Decimal = Field(default=Decimal("0"), ge=0)
    days_since_previous_invoice: float | None = Field(default=None, ge=0)
    same_day_invoice_count: int = Field(default=0, ge=0)
    identical_amount_count_30d: int = Field(default=0, ge=0)
    payment_count_7d: int = Field(default=0, ge=0)
    payment_count_30d: int = Field(default=0, ge=0)


class ModelReference(BaseModel):
    name: str | None
    version: str | None
    algorithm: str | None
    trained_at: str | None
    dataset_fingerprint: str | None


class AnomalyResult(BaseModel):
    score: float
    raw_score: float
    threshold: float
    is_anomaly: bool
    method: str
    meaning: str


class FraudResult(BaseModel):
    probability: float
    threshold: float
    is_fraud: bool
    method: str
    meaning: str


class FeatureContribution(BaseModel):
    feature: str
    value: float | None
    contribution: float
    importance: float


class InferenceResult(BaseModel):
    model: ModelReference
    anomaly: AnomalyResult
    fraud: FraudResult
    risk_level: str
    top_factors: list[FeatureContribution]
    disclaimer: str
    invoice_id: uuid.UUID | None = None
    vendor_id: str | None = None
    transaction_id: str | None = None


class ModelInfoRead(BaseModel):
    id: uuid.UUID
    name: str
    version: str
    algorithm: str
    artifact_path: str
    dataset_fingerprint: str | None
    training_rows: int
    feature_count: int
    is_active: bool
    trained_at: datetime | None
    metrics: dict[str, Any] | None = None


class ModelListResponse(BaseModel):
    items: list[ModelInfoRead]
    active_version: str | None
    disclaimer: str


class EvaluationResponse(BaseModel):
    name: str
    version: str
    dataset_fingerprint: str | None
    metrics: dict[str, Any]
    feature_importance: list[dict[str, Any]] | None = None
    disclaimer: str


class VendorRiskInvoice(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str
    invoice_date: date | None
    total_amount: Decimal
    fraud_probability: float
    anomaly_score: float
    risk_level: str


class VendorRiskResponse(BaseModel):
    vendor_id: uuid.UUID
    vendor_name: str
    invoice_count: int
    total_amount: Decimal
    insufficient_data: bool
    risk_level: str
    mean_fraud_probability: float | None
    max_fraud_probability: float | None
    mean_anomaly_score: float | None
    max_anomaly_score: float | None
    flagged_invoice_count: int
    duplicate_alert_count: int
    open_alert_count: int
    profile_change_count: int
    top_drivers: list[FeatureContribution]
    recent_invoices: list[VendorRiskInvoice]
    model: ModelReference | None
    disclaimer: str
