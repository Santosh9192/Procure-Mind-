"""Evaluation metrics for the fraud classifier and the anomaly detector."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from ml.config import DEFAULT_FRAUD_THRESHOLD


def _safe_auc(function, y_true: np.ndarray, scores: np.ndarray) -> float | None:
    if len(np.unique(y_true)) < 2:
        return None
    return float(function(y_true, scores))


def choose_threshold(y_true: np.ndarray, probabilities: np.ndarray) -> float:
    """Pick the probability threshold with the best F1 score on validation data."""
    if len(np.unique(y_true)) < 2:
        return DEFAULT_FRAUD_THRESHOLD
    candidates = np.unique(np.round(np.concatenate([probabilities, np.linspace(0.05, 0.95, 19)]), 4))
    best_threshold, best_f1 = DEFAULT_FRAUD_THRESHOLD, -1.0
    for threshold in candidates:
        f1 = f1_score(y_true, (probabilities >= threshold).astype(int), zero_division=0)
        if f1 > best_f1:
            best_threshold, best_f1 = float(threshold), float(f1)
    return round(best_threshold, 4)


def classification_metrics(
    y_true: np.ndarray, probabilities: np.ndarray, *, threshold: float
) -> dict[str, object]:
    y_true = np.asarray(y_true, dtype=int)
    probabilities = np.asarray(probabilities, dtype=float)
    predictions = (probabilities >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, predictions, labels=[0, 1]).ravel()
    false_positive_rate = float(fp / (fp + tn)) if (fp + tn) else 0.0
    return {
        "rows": int(len(y_true)),
        "positives": int(y_true.sum()),
        "threshold": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, predictions, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, predictions, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, predictions, zero_division=0)), 4),
        "pr_auc": round(_safe_auc(average_precision_score, y_true, probabilities) or 0.0, 4),
        "roc_auc": round(_safe_auc(roc_auc_score, y_true, probabilities) or 0.0, 4),
        "false_positive_rate": round(false_positive_rate, 4),
        "confusion_matrix": {"true_negative": int(tn), "false_positive": int(fp), "false_negative": int(fn), "true_positive": int(tp)},
    }


def anomaly_metrics(y_true: np.ndarray, anomaly_scores: np.ndarray, *, threshold: float) -> dict[str, object]:
    """Anomaly metrics use the labelled synthetic anomaly scenarios."""
    y_true = np.asarray(y_true, dtype=int)
    anomaly_scores = np.asarray(anomaly_scores, dtype=float)
    predictions = (anomaly_scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, predictions, labels=[0, 1]).ravel()
    return {
        "rows": int(len(y_true)),
        "anomalies": int(y_true.sum()),
        "threshold_score": round(float(threshold), 4),
        "precision": round(float(precision_score(y_true, predictions, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, predictions, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, predictions, zero_division=0)), 4),
        "pr_auc": round(_safe_auc(average_precision_score, y_true, anomaly_scores / 100.0) or 0.0, 4),
        "roc_auc": round(_safe_auc(roc_auc_score, y_true, anomaly_scores) or 0.0, 4),
        "false_positive_rate": round(float(fp / (fp + tn)) if (fp + tn) else 0.0, 4),
        "confusion_matrix": {
            "true_negative": int(tn),
            "false_positive": int(fp),
            "false_negative": int(fn),
            "true_positive": int(tp),
        },
    }
