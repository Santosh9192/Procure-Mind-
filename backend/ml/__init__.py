"""Procurement machine-learning module.

This package is deliberately separate from ``app``: it trains models from
synthetic data and produces joblib artifacts. The API layer only loads the
artifacts and runs inference.

The models are trained on synthetic data. Their metrics must never be read as
real-world fraud detection accuracy.
"""

from ml.config import (
    ANOMALY_MODEL_NAME,
    CLASSIFIER_MODEL_NAME,
    FEATURE_COLUMNS,
    MODEL_VERSION_NAME,
    RISK_DISCLAIMER,
    SEED,
)

__all__ = [
    "ANOMALY_MODEL_NAME",
    "CLASSIFIER_MODEL_NAME",
    "FEATURE_COLUMNS",
    "MODEL_VERSION_NAME",
    "RISK_DISCLAIMER",
    "SEED",
]
