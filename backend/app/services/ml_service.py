"""Load persisted ML models and score invoices, transactions and vendors.

Money remains ``Decimal`` everywhere in the application. Values are converted
to float only at the boundary of the ML feature matrix.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from statistics import mean, median, pstdev
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ServiceUnavailableError
from app.models.document import Document
from app.models.enums import AlertCategory, AlertStatus
from app.models.invoice import Invoice
from app.models.ml_model import MlModelVersion
from app.models.risk_alert import RiskAlert
from app.models.vendor_profile_change import VendorProfileChange
from app.schemas.ml import (
    ModelInfoRead,
    ModelListResponse,
    ModelReference,
    TransactionScoreRequest,
    VendorRiskInvoice,
    VendorRiskResponse,
)
from app.services import invoice_service, vendor_service
from ml.config import MODEL_NAME, RISK_DISCLAIMER
from ml.features import features_from_snapshot
from ml.inference import ModelBundle, load_bundle

_DEFAULT_MODEL_NAME = MODEL_NAME
_VENDOR_HISTORY_LIMIT = 200
_SCORE_HISTORY_LIMIT = 100


def _model_query():
    return select(MlModelVersion).where(MlModelVersion.name == _DEFAULT_MODEL_NAME)


def list_model_rows(db: Session, *, limit: int = 50) -> list[MlModelVersion]:
    return list(
        db.scalars(
            _model_query()
            .order_by(MlModelVersion.trained_at.desc().nullslast(), MlModelVersion.version.desc())
            .limit(limit)
        ).all()
    )


def get_model_row(db: Session, *, version: str | None = None) -> MlModelVersion:
    statement = _model_query()
    if version:
        statement = statement.where(MlModelVersion.version == version)
    else:
        statement = statement.where(MlModelVersion.is_active.is_(True))
    row = db.scalar(statement.order_by(MlModelVersion.trained_at.desc().nullslast()).limit(1))
    if row is None:
        raise NotFoundError(
            "No trained model is available. Run the training script first.",
            code="model_not_found",
        )
    return row


def _bundle(row: MlModelVersion) -> ModelBundle:
    try:
        return load_bundle(row.artifact_path)
    except FileNotFoundError as exc:
        raise ServiceUnavailableError(
            "The saved model files are missing. Retrain the model.", code="model_unavailable"
        ) from exc


def _reference(bundle: ModelBundle) -> ModelReference:
    metadata = bundle.metadata
    return ModelReference(
        name=metadata.get("model_name"),
        version=metadata.get("version"),
        algorithm=metadata.get("classifier", {}).get("algorithm"),
        trained_at=metadata.get("saved_at"),
        dataset_fingerprint=metadata.get("dataset_fingerprint"),
    )


def _serialize_model(row: MlModelVersion, *, include_metrics: bool = False) -> ModelInfoRead:
    return ModelInfoRead(
        id=row.id,
        name=row.name,
        version=row.version,
        algorithm=row.algorithm,
        artifact_path=row.artifact_path,
        dataset_fingerprint=row.dataset_fingerprint,
        training_rows=row.training_rows,
        feature_count=len(row.feature_names or []),
        is_active=row.is_active,
        trained_at=row.trained_at,
        metrics=row.metrics if include_metrics else None,
    )


def register_model_run(db: Session, *, outcome: Any, activate: bool = True) -> MlModelVersion:
    """Save a training outcome in the model registry and (optionally) activate it."""
    run = outcome.run
    trained_at = None
    saved_at = run.metadata.get("saved_at")
    if saved_at:
        try:
            trained_at = datetime.fromisoformat(str(saved_at))
        except ValueError:
            trained_at = None
    if activate:
        for existing in db.scalars(_model_query().where(MlModelVersion.is_active.is_(True))).all():
            existing.is_active = False
    row = MlModelVersion(
        name=run.model_name,
        version=run.version,
        algorithm=str(run.metadata.get("classifier", {}).get("algorithm") or "RandomForestClassifier"),
        artifact_path=str(run.artifact_path),
        dataset_fingerprint=run.metadata.get("dataset_fingerprint"),
        training_rows=int(run.metadata.get("training_rows") or 0),
        feature_names=list(run.metadata.get("feature_columns") or []),
        metrics=run.metrics,
        model_metadata=run.metadata,
        is_active=bool(activate),
        trained_at=trained_at,
    )
    db.add(row)
    db.commit()
    return row


def list_models(db: Session, *, limit: int = 50) -> ModelListResponse:
    rows = list_model_rows(db, limit=limit)
    active = next((row.version for row in rows if row.is_active), None)
    return ModelListResponse(
        items=[_serialize_model(row) for row in rows],
        active_version=active,
        disclaimer=RISK_DISCLAIMER,
    )


def model_info(db: Session, *, version: str | None = None) -> ModelInfoRead:
    return _serialize_model(get_model_row(db, version=version), include_metrics=True)


def evaluation_report(db: Session, *, version: str | None = None) -> dict[str, Any]:
    row = get_model_row(db, version=version)
    bundle = _bundle(row)
    return {
        "name": row.name,
        "version": row.version,
        "dataset_fingerprint": row.dataset_fingerprint,
        "metrics": bundle.metrics,
        "feature_importance": bundle.feature_importance,
        "disclaimer": RISK_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Inference
# ---------------------------------------------------------------------------


def _score_with_bundle(bundle: ModelBundle, snapshot: dict[str, float | None]) -> dict[str, Any]:
    return bundle.score(features_from_snapshot(snapshot))


def score_transaction(db: Session, payload: TransactionScoreRequest) -> dict[str, Any]:
    row = get_model_row(db)
    bundle = _bundle(row)
    snapshot = payload.model_dump()
    result = _score_with_bundle(bundle, snapshot)
    result["vendor_id"] = payload.vendor_id
    result["transaction_id"] = payload.transaction_id
    return result


def _invoice_snapshot(db: Session, *, invoice: Invoice) -> dict[str, float | None]:
    organization_id = invoice.organization_id
    invoice_date = invoice.invoice_date
    prior = list(
        db.scalars(
            select(Invoice)
            .where(
                Invoice.organization_id == organization_id,
                Invoice.vendor_id == invoice.vendor_id,
                Invoice.id != invoice.id,
                Invoice.invoice_date.is_not(None),
                Invoice.invoice_date <= invoice_date,
            )
            .order_by(Invoice.invoice_date.desc(), Invoice.created_at.desc())
            .limit(_VENDOR_HISTORY_LIMIT)
        ).all()
    )
    amounts = [float(row.total_amount) for row in prior]
    prior_dates = [row.invoice_date for row in prior if row.invoice_date is not None]
    window_7d = [amount for amount, when in zip(amounts, prior_dates) if (invoice_date - when).days <= 7]
    window_30d = [amount for amount, when in zip(amounts, prior_dates) if (invoice_date - when).days <= 30]
    same_day = sum(1 for when in prior_dates if when == invoice_date)
    amount = float(invoice.total_amount)
    identical_30d = sum(
        1 for value, when in zip(amounts, prior_dates) if (invoice_date - when).days <= 30 and abs(value - amount) <= 0.01
    )
    duplicate_number = db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.organization_id == organization_id,
            Invoice.vendor_id == invoice.vendor_id,
            Invoice.invoice_number == invoice.invoice_number,
            Invoice.id != invoice.id,
            Invoice.invoice_date < invoice_date,
        )
    )
    duplicate_document = 0
    document = db.scalar(
        select(Document)
        .where(Document.organization_id == organization_id, Document.invoice_id == invoice.id)
        .order_by(Document.created_at.asc())
        .limit(1)
    )
    if document is not None:
        duplicate_document = int(
            db.scalar(
                select(func.count()).select_from(Document).where(
                    Document.organization_id == organization_id,
                    Document.checksum_sha256 == document.checksum_sha256,
                    Document.id != document.id,
                )
            )
            or 0
        )

    profile_change = db.scalar(
        select(VendorProfileChange)
        .where(
            VendorProfileChange.organization_id == organization_id,
            VendorProfileChange.vendor_id == invoice.vendor_id,
            VendorProfileChange.created_at <= datetime.combine(invoice_date, datetime.min.time(), tzinfo=timezone.utc),
        )
        .order_by(VendorProfileChange.created_at.desc())
        .limit(1)
    )
    profile_flag = 0
    profile_days: float | None = None
    if profile_change is not None:
        changed_at = profile_change.created_at
        if changed_at.tzinfo is None:
            changed_at = changed_at.replace(tzinfo=timezone.utc)
        days = (datetime.combine(invoice_date, datetime.min.time(), tzinfo=timezone.utc) - changed_at).days
        if 0 <= days <= 30:
            profile_flag = 1
            profile_days = float(days)

    po_amount = None
    quantity = None
    po_quantity = None
    unit_price = None
    po_unit_price = None
    purchase_order = invoice.purchase_order
    if purchase_order is not None:
        po_amount = float(purchase_order.total_amount)
        po_item = None
        if invoice.items:
            first_item = invoice.items[0]
            quantity = float(first_item.quantity)
            unit_price = float(first_item.unit_price)
            po_item = next(
                (item for item in purchase_order.items if item.id == first_item.purchase_order_item_id), None
            )
        if po_item is None and purchase_order.items:
            po_item = purchase_order.items[0]
            po_quantity = float(po_item.quantity)
            po_unit_price = float(po_item.unit_price)
        if po_item is not None:
            po_quantity = float(po_item.quantity)
            po_unit_price = float(po_item.unit_price)

    tenure_days = 0.0
    if invoice.vendor is not None and invoice.vendor.created_at is not None:
        created = invoice.vendor.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        tenure_days = max(0.0, float((datetime.combine(invoice_date, datetime.min.time(), tzinfo=timezone.utc) - created).days))

    return {
        "amount": amount,
        "po_amount": po_amount,
        "invoice_quantity": quantity,
        "po_quantity": po_quantity,
        "unit_price": unit_price,
        "po_unit_price": po_unit_price,
        "duplicate_number_flag": float(bool(duplicate_number)),
        "duplicate_document_flag": float(bool(duplicate_document)),
        "vendor_profile_change_flag": float(profile_flag),
        "vendor_profile_change_days_ago": profile_days,
        "vendor_tenure_days": tenure_days,
        "vendor_mean_amount": mean(amounts) if amounts else None,
        "vendor_median_amount": median(amounts) if amounts else None,
        "vendor_std_amount": pstdev(amounts) if len(amounts) > 1 else None,
        "vendor_max_amount": max(amounts) if amounts else None,
        "previous_invoice_amount": amounts[0] if amounts else None,
        "vendor_prior_invoice_count": float(len(amounts)),
        "vendor_transaction_count_30d": float(len(window_30d)),
        "vendor_amount_30d": float(sum(window_30d)),
        "vendor_amount_7d": float(sum(window_7d)),
        "days_since_previous_invoice": float((invoice_date - prior_dates[0]).days) if prior_dates else None,
        "same_day_invoice_count": float(same_day),
        "identical_amount_count_30d": float(identical_30d),
        "payment_count_7d": float(len(window_7d)),
        "payment_count_30d": float(len(window_30d)),
    }


def score_invoice(db: Session, *, organization_id: uuid.UUID, invoice_id: uuid.UUID) -> dict[str, Any]:
    invoice = invoice_service.get_invoice(db, organization_id=organization_id, invoice_id=invoice_id)
    row = get_model_row(db)
    bundle = _bundle(row)
    result = _score_with_bundle(bundle, _invoice_snapshot(db, invoice=invoice))
    result["invoice_id"] = invoice.id
    result["vendor_id"] = str(invoice.vendor_id)
    return result


# ---------------------------------------------------------------------------
# Vendor risk analysis
# ---------------------------------------------------------------------------


def _risk_rank(level: str) -> int:
    return {"low": 0, "medium": 1, "high": 2, "critical": 3}.get(level, 0)


def vendor_risk(
    db: Session, *, organization_id: uuid.UUID, vendor_id: uuid.UUID, limit: int = 25
) -> VendorRiskResponse:
    vendor = vendor_service.get_vendor(db, organization_id=organization_id, vendor_id=vendor_id)
    row = get_model_row(db)
    bundle = _bundle(row)

    total_count = db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.organization_id == organization_id, Invoice.vendor_id == vendor_id
        )
    ) or 0
    invoices = list(
        db.scalars(
            select(Invoice)
            .where(Invoice.organization_id == organization_id, Invoice.vendor_id == vendor_id)
            .order_by(Invoice.invoice_date.desc().nullslast(), Invoice.created_at.desc())
            .limit(limit)
        ).all()
    )
    duplicate_alerts = db.scalar(
        select(func.count()).select_from(RiskAlert).where(
            RiskAlert.organization_id == organization_id,
            RiskAlert.vendor_id == vendor_id,
            RiskAlert.category == AlertCategory.DUPLICATE,
        )
    ) or 0
    open_alerts = db.scalar(
        select(func.count()).select_from(RiskAlert).where(
            RiskAlert.organization_id == organization_id,
            RiskAlert.vendor_id == vendor_id,
            RiskAlert.status.in_([AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED, AlertStatus.INVESTIGATING]),
        )
    ) or 0
    profile_changes = db.scalar(
        select(func.count()).select_from(VendorProfileChange).where(
            VendorProfileChange.organization_id == organization_id,
            VendorProfileChange.vendor_id == vendor_id,
        )
    ) or 0

    recent: list[VendorRiskInvoice] = []
    probabilities: list[float] = []
    anomalies: list[float] = []
    driver_scores: dict[str, float] = {}
    flagged = 0
    for invoice in invoices:
        result = _score_with_bundle(bundle, _invoice_snapshot(db, invoice=invoice))
        probabilities.append(result["fraud"]["probability"])
        anomalies.append(result["anomaly"]["score"])
        if result["fraud"]["is_fraud"] or result["anomaly"]["is_anomaly"]:
            flagged += 1
        for factor in result["top_factors"]:
            driver_scores[factor["feature"]] = driver_scores.get(factor["feature"], 0.0) + factor["contribution"]
        recent.append(
            VendorRiskInvoice(
                invoice_id=invoice.id,
                invoice_number=invoice.invoice_number,
                invoice_date=invoice.invoice_date,
                total_amount=invoice.total_amount,
                fraud_probability=result["fraud"]["probability"],
                anomaly_score=result["anomaly"]["score"],
                risk_level=result["risk_level"],
            )
        )

    drivers = [
        {
            "feature": feature,
            "value": None,
            "contribution": round(score, 6),
            "importance": 0.0,
        }
        for feature, score in sorted(driver_scores.items(), key=lambda item: item[1], reverse=True)[:5]
    ]
    importances = {item["feature"]: item["importance"] for item in bundle.feature_importance}
    for driver in drivers:
        driver["importance"] = importances.get(driver["feature"], 0.0)

    risk_level = "low"
    if recent:
        risk_level = max((item.risk_level for item in recent), key=_risk_rank)
        if mean(probabilities) >= 0.3 and _risk_rank(risk_level) < _risk_rank("medium"):
            risk_level = "medium"
    total_amount = db.scalar(
        select(func.coalesce(func.sum(Invoice.total_amount), 0)).where(
            Invoice.organization_id == organization_id, Invoice.vendor_id == vendor_id
        )
    )
    return VendorRiskResponse(
        vendor_id=vendor.id,
        vendor_name=vendor.name,
        invoice_count=int(total_count),
        total_amount=total_amount,
        insufficient_data=not recent,
        risk_level=risk_level,
        mean_fraud_probability=round(mean(probabilities), 4) if probabilities else None,
        max_fraud_probability=round(max(probabilities), 4) if probabilities else None,
        mean_anomaly_score=round(mean(anomalies), 2) if anomalies else None,
        max_anomaly_score=round(max(anomalies), 2) if anomalies else None,
        flagged_invoice_count=flagged,
        duplicate_alert_count=int(duplicate_alerts),
        open_alert_count=int(open_alerts),
        profile_change_count=int(profile_changes),
        top_drivers=drivers,
        recent_invoices=recent,
        model=_reference(bundle),
        disclaimer=RISK_DISCLAIMER,
    )
