"""Unit tests for synthetic data, features, splitting and training."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ml.config import FEATURE_COLUMNS, FRAUD_SCENARIOS
from ml.features import compute_features, features_from_snapshot
from ml.inference import ModelBundle
from ml.pipeline import train_model
from ml.preprocessing import split_dataset, vendor_group
from ml.synthetic import generate_synthetic_dataset


@pytest.fixture(scope="module")
def dataset():
    return generate_synthetic_dataset(seed=7, months=12, vendor_count=32)


def test_synthetic_dataset_is_reproducible_and_labelled(dataset) -> None:
    same = generate_synthetic_dataset(seed=7, months=12, vendor_count=32)
    assert dataset.frame.equals(same.frame)
    assert len(dataset.frame) > 300
    assert set(dataset.frame["scenario"]) == {
        "normal",
        "duplicate_invoice",
        "abnormal_amount",
        "po_mismatch",
        "unusual_vendor_behavior",
        "repeated_payment",
        "sudden_price_increase",
        "profile_change",
    }
    frame = dataset.frame
    assert (frame["amount"] > 0).all()
    assert frame["is_fraud"].isin([0, 1]).all()
    assert frame["is_anomaly"].isin([0, 1]).all()
    # Fraud labels follow the scenario definition; PO mismatch and profile changes are anomalies only.
    fraud_scenarios = set(frame.loc[frame["is_fraud"] == 1, "scenario"])
    assert fraud_scenarios <= FRAUD_SCENARIOS
    assert frame.loc[frame["scenario"] == "po_mismatch", "is_fraud"].sum() == 0
    assert frame.loc[frame["scenario"] == "normal", "is_anomaly"].sum() == 0
    assert frame.loc[frame["scenario"] == "duplicate_invoice", "duplicate_number_flag"].min() == 1
    assert frame.loc[frame["scenario"] == "profile_change", "profile_change_flag"].min() == 1

    other_seed = generate_synthetic_dataset(seed=8, months=12, vendor_count=32)
    assert not frame.equals(other_seed.frame)


def test_features_only_use_past_history() -> None:
    frame = pd.DataFrame(
        [
            {
                "transaction_id": "T1",
                "vendor_id": "V1",
                "invoice_date": pd.Timestamp("2026-01-01"),
                "invoice_number": "A-1",
                "amount": 100.0,
                "po_amount": np.nan,
                "invoice_quantity": np.nan,
                "po_quantity": np.nan,
                "unit_price": np.nan,
                "po_unit_price": np.nan,
                "duplicate_number_flag": 0,
                "duplicate_document_flag": 0,
                "profile_change_flag": 0,
                "profile_change_days_ago": np.nan,
                "vendor_tenure_days": 100,
            },
            {
                "transaction_id": "T2",
                "vendor_id": "V1",
                "invoice_date": pd.Timestamp("2026-01-10"),
                "invoice_number": "A-2",
                "amount": 200.0,
                "po_amount": 200.0,
                "invoice_quantity": 10,
                "po_quantity": 10,
                "unit_price": 20.0,
                "po_unit_price": 20.0,
                "duplicate_number_flag": 0,
                "duplicate_document_flag": 0,
                "profile_change_flag": 0,
                "profile_change_days_ago": np.nan,
                "vendor_tenure_days": 109,
            },
            {
                "transaction_id": "T3",
                "vendor_id": "V1",
                "invoice_date": pd.Timestamp("2026-01-12"),
                "invoice_number": "A-3",
                "amount": 200.0,
                "po_amount": 250.0,
                "invoice_quantity": 12,
                "po_quantity": 10,
                "unit_price": 20.0,
                "po_unit_price": 25.0,
                "duplicate_number_flag": 1,
                "duplicate_document_flag": 0,
                "profile_change_flag": 1,
                "profile_change_days_ago": 3,
                "vendor_tenure_days": 111,
            },
        ]
    )
    features = compute_features(frame).set_index("transaction_id")
    assert set(FEATURE_COLUMNS) <= set(features.columns)
    first = features.loc["T1"]
    assert np.isnan(first["amount_vs_vendor_mean_ratio"])
    assert first["vendor_prior_invoice_count"] == 0
    assert first["payment_count_7d"] == 0

    second = features.loc["T2"]
    assert second["vendor_prior_invoice_count"] == 1
    assert second["amount_vs_vendor_mean_ratio"] == pytest.approx(2.0)
    assert second["days_since_previous_invoice"] == pytest.approx(9.0)
    assert second["identical_amount_count_30d"] == 0
    assert second["payment_count_7d"] == 0
    assert second["po_amount_difference_pct"] == pytest.approx(0.0)

    third = features.loc["T3"]
    assert third["vendor_prior_invoice_count"] == 2
    assert third["identical_amount_count_30d"] == 1  # T2 has the same amount, within 30 days
    assert third["same_day_invoice_count"] == 0
    assert third["po_amount_difference_pct"] == pytest.approx(-20.0)
    assert third["po_quantity_variance_pct"] == pytest.approx(20.0)
    assert third["po_unit_price_variance_pct"] == pytest.approx(-20.0)
    assert third["duplicate_number_flag"] == 1
    assert third["vendor_profile_change_days_ago"] == 3

    # Snapshot inference path gives the same values for the same history.
    snapshot = features_from_snapshot(
        {
            "amount": 200.0,
            "po_amount": 250.0,
            "invoice_quantity": 12,
            "po_quantity": 10,
            "unit_price": 20.0,
            "po_unit_price": 25.0,
            "vendor_mean_amount": 150.0,
            "vendor_median_amount": 150.0,
            "vendor_std_amount": 50.0,
            "vendor_max_amount": 200.0,
            "previous_invoice_amount": 200.0,
            "vendor_prior_invoice_count": 2,
            "vendor_transaction_count_30d": 2,
            "vendor_amount_30d": 300.0,
            "vendor_amount_7d": 200.0,
            "days_since_previous_invoice": 2.0,
            "same_day_invoice_count": 0,
            "identical_amount_count_30d": 1,
            "payment_count_7d": 1,
            "payment_count_30d": 2,
            "duplicate_number_flag": 1,
            "duplicate_document_flag": 0,
            "vendor_profile_change_flag": 1,
            "vendor_profile_change_days_ago": 3,
            "vendor_tenure_days": 111,
        }
    )
    assert set(snapshot) == set(FEATURE_COLUMNS)
    assert snapshot["amount_vs_vendor_mean_ratio"] == pytest.approx(200 / 150)
    assert snapshot["po_amount_difference_pct"] == pytest.approx(-20.0)
    assert snapshot["has_po"] == 1.0


def test_splits_are_vendor_disjoint_and_stable(dataset) -> None:
    features = compute_features(dataset.frame)
    first = split_dataset(features)
    second = split_dataset(features)
    vendor_sets = {name: set(first.frame.iloc[index]["vendor_id"]) for name, index in first.splits.items()}
    assert vendor_sets["train"].isdisjoint(vendor_sets["validation"])
    assert vendor_sets["train"].isdisjoint(vendor_sets["test"])
    assert vendor_sets["validation"].isdisjoint(vendor_sets["test"])
    for name in first.splits:
        assert np.array_equal(first.splits[name], second.splits[name])
    assert all(vendor_group(vendor) in {0, 1, 2, 3, 4, 5} for vendor in vendor_sets["train"])


def test_training_saves_models_and_versioned_metrics(tmp_path) -> None:
    first = train_model(artifact_root=tmp_path, vendor_count=28, months=12, seed=42)
    assert first.version == "v1"
    for filename in ("preprocessor.joblib", "classifier.joblib", "anomaly.joblib", "metadata.json", "metrics.json"):
        assert (first.artifact_path / filename).exists(), filename
    metrics = first.metrics
    for split in ("train", "validation", "test"):
        report = metrics["classifier"][split]
        for key in ("precision", "recall", "f1", "pr_auc", "roc_auc", "false_positive_rate", "confusion_matrix"):
            assert key in report
    assert 0 <= metrics["classifier"]["test"]["f1"] <= 1
    assert 0 <= metrics["classifier"]["test"]["false_positive_rate"] <= 1
    assert metrics["anomaly"]["test"]["threshold_score"] >= 0

    second = train_model(artifact_root=tmp_path, vendor_count=28, months=12, seed=42)
    assert second.version == "v2"
    # Same seed and data: identical inputs and identical evaluation.
    assert second.metrics["dataset"]["dataset_fingerprint"] == metrics["dataset"]["dataset_fingerprint"]
    assert second.metrics["classifier"]["test"] == metrics["classifier"]["test"]
    assert second.metrics["anomaly"]["test"] == metrics["anomaly"]["test"]


def test_model_bundle_scoring_is_stable_and_explained(tmp_path) -> None:
    outcome = train_model(artifact_root=tmp_path, vendor_count=28, months=12, seed=42)
    bundle = ModelBundle.load(outcome.artifact_path)
    row = {
        "amount": 24000.0,
        "log_amount": 10.09,
        "amount_zscore_vendor": 4.2,
        "vendor_prior_invoice_count": 20,
        "payment_count_7d": 6,
        "identical_amount_count_30d": 3,
        "has_po": 0.0,
        "round_amount_flag": 1.0,
    }
    first = bundle.score(row)
    second = bundle.score(row)
    assert first["fraud"]["probability"] == second["fraud"]["probability"]
    assert first["anomaly"]["score"] == second["anomaly"]["score"]
    assert 0 <= first["anomaly"]["score"] <= 100
    assert 0 <= first["fraud"]["probability"] <= 1
    assert first["risk_level"] in {"low", "medium", "high", "critical"}
    assert len(first["top_factors"]) == 5
    assert first["anomaly"]["method"] == "IsolationForest"
    assert first["fraud"]["method"] == "RandomForestClassifier"
    assert "not a fraud probability" in first["anomaly"]["meaning"].lower()
    assert "synthetic" in first["disclaimer"].lower()
    assert bundle.metadata["feature_columns"] == FEATURE_COLUMNS
