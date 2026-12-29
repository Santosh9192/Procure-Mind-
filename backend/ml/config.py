"""Configuration for the procurement ML module."""

from __future__ import annotations

from pathlib import Path

SEED = 42

MODEL_NAME = "procurement_risk"
CLASSIFIER_MODEL_NAME = "procurement_fraud_classifier"
ANOMALY_MODEL_NAME = "procurement_anomaly_isolation_forest"
MODEL_VERSION_NAME = MODEL_NAME

ARTIFACT_DIR_NAME = "artifacts"

RISK_DISCLAIMER = (
    "This model is trained on synthetic procurement data. Scores and metrics describe "
    "behaviour on that synthetic dataset only and are not evidence of real-world fraud "
    "detection accuracy. Use the output as one signal in a human review process."
)

# ---------------------------------------------------------------------------
# Synthetic dataset
# ---------------------------------------------------------------------------

DATASET_START = "2025-01-01"
DATASET_MONTHS = 18
VENDOR_COUNT = 64
# Scenario choice per generated invoice. Fraud-like scenarios stay rare, as in
# real procurement, but often create more than one row (bursts, repeats).
SCENARIO_WEIGHTS: dict[str, float] = {
    "normal": 0.94,
    "duplicate_invoice": 0.01,
    "abnormal_amount": 0.01,
    "po_mismatch": 0.012,
    "unusual_vendor_behavior": 0.006,
    "repeated_payment": 0.006,
    "sudden_price_increase": 0.008,
    "profile_change": 0.008,
}

# Scenario types that are labelled as fraud. The other non-normal scenarios are
# control failures / anomalies: the anomaly model should flag them, while the
# fraud classifier is not taught that they are fraud.
FRAUD_SCENARIOS = {
    "duplicate_invoice",
    "abnormal_amount",
    "unusual_vendor_behavior",
    "repeated_payment",
}
ANOMALY_SCENARIOS = set(SCENARIO_WEIGHTS) - {"normal"}

# ---------------------------------------------------------------------------
# Feature contract
# ---------------------------------------------------------------------------

FEATURE_COLUMNS: list[str] = [
    "amount",
    "log_amount",
    "amount_vs_vendor_mean_ratio",
    "amount_vs_vendor_median_ratio",
    "amount_zscore_vendor",
    "amount_vs_vendor_max_ratio",
    "amount_vs_previous_invoice_ratio",
    "vendor_prior_invoice_count",
    "vendor_transaction_count_30d",
    "vendor_amount_30d",
    "vendor_amount_7d",
    "days_since_previous_invoice",
    "same_day_invoice_count",
    "identical_amount_count_30d",
    "payment_count_7d",
    "payment_count_30d",
    "has_po",
    "invoice_po_amount_ratio",
    "po_amount_difference_pct",
    "po_quantity_variance_pct",
    "po_unit_price_variance_pct",
    "duplicate_number_flag",
    "duplicate_document_flag",
    "vendor_profile_change_flag",
    "vendor_profile_change_days_ago",
    "round_amount_flag",
    "vendor_tenure_days",
]

CLASSIFIER_PARAMETERS = {
    "n_estimators": 300,
    "max_depth": 12,
    "min_samples_leaf": 3,
    "class_weight": "balanced",
    "n_jobs": -1,
}

ANOMALY_PARAMETERS = {
    "n_estimators": 200,
    "contamination": 0.03,
    "max_samples": "auto",
}

# Decision thresholds used when no validation set is available.
DEFAULT_FRAUD_THRESHOLD = 0.5
DEFAULT_ANOMALY_QUANTILE = 0.95

RISK_LEVELS: list[tuple[float, str]] = [
    (0.8, "critical"),
    (0.6, "high"),
    (0.35, "medium"),
    (0.0, "low"),
]


def default_artifact_root(backend_dir: Path | None = None) -> Path:
    base = backend_dir or Path(__file__).resolve().parents[1]
    return base / ARTIFACT_DIR_NAME
