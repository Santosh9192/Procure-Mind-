"""Reproducible training pipeline: data -> features -> split -> fit -> evaluate -> save."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ml.anomaly import AnomalyDetector
from ml.classifier import FraudClassifier
from ml.config import (
    ANOMALY_PARAMETERS,
    CLASSIFIER_PARAMETERS,
    FEATURE_COLUMNS,
    MODEL_NAME,
    SEED,
    default_artifact_root,
)
from ml.evaluation import anomaly_metrics, choose_threshold, classification_metrics
from ml.features import compute_features
from ml.persistence import SavedRun, next_version, save_run
from ml.preprocessing import (
    build_preprocessor,
    dataset_fingerprint,
    split_dataset,
)
from ml.synthetic import SyntheticDataset, generate_synthetic_dataset


@dataclass
class TrainingOutcome:
    run: SavedRun
    metrics: dict[str, Any]
    dataset: SyntheticDataset

    @property
    def version(self) -> str:
        return self.run.version

    @property
    def artifact_path(self) -> Path:
        return self.run.artifact_path


def _labels(frame, indices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    subset = frame.iloc[indices]
    return subset["is_fraud"].to_numpy(dtype=int), subset["is_anomaly"].to_numpy(dtype=int)


def train_model(
    *,
    artifact_root: Path | str | None = None,
    seed: int = SEED,
    months: int | None = None,
    vendor_count: int | None = None,
    dataset: SyntheticDataset | None = None,
    model_name: str = MODEL_NAME,
) -> TrainingOutcome:
    """Train both models and persist a new version. Same seed gives the same result."""
    root = Path(artifact_root) if artifact_root is not None else default_artifact_root()
    if dataset is None:
        dataset = generate_synthetic_dataset(
            seed=seed,
            **({"months": months} if months is not None else {}),
            **({"vendor_count": vendor_count} if vendor_count is not None else {}),
        )
    features = compute_features(dataset.frame)
    split = split_dataset(features)

    train_features, train_fraud, train_anomaly, _ = split.subset("train")
    validation_features, validation_fraud, validation_anomaly, _ = split.subset("validation")
    test_features, test_fraud, test_anomaly, _ = split.subset("test")

    if train_fraud.sum() == 0 or train_fraud.sum() == len(train_fraud):
        raise ValueError("The training split needs both fraud and non-fraud rows.")
    if validation_fraud.sum() == 0:
        raise ValueError("The validation split has no fraud rows; adjust the seed or vendor count.")

    preprocessor = build_preprocessor(seed=seed)
    transformed_train = preprocessor.fit_transform(train_features)
    transformed_validation = preprocessor.transform(validation_features)
    transformed_test = preprocessor.transform(test_features)

    # Anomaly detection learns normality only: normal training rows, no labels.
    normal_train = transformed_train[train_anomaly == 0]
    anomaly = AnomalyDetector.fit(normal_train, seed=seed, contamination=ANOMALY_PARAMETERS["contamination"])
    anomaly.calibrate(anomaly.score(transformed_validation), validation_anomaly)

    classifier = FraudClassifier.fit(transformed_train, train_fraud, seed=seed)
    validation_probabilities = classifier.probabilities(transformed_validation)
    classifier.threshold = choose_threshold(validation_fraud, validation_probabilities)

    def classifier_report(features: np.ndarray, labels: np.ndarray) -> dict[str, Any]:
        return classification_metrics(labels, classifier.probabilities(features), threshold=classifier.threshold)

    def anomaly_report(features: np.ndarray, labels: np.ndarray) -> dict[str, Any]:
        return anomaly_metrics(labels, anomaly.score(features), threshold=anomaly.anomaly_threshold)

    metrics: dict[str, Any] = {
        "dataset": {
            **dataset.description,
            "feature_count": len(FEATURE_COLUMNS),
            "dataset_fingerprint": dataset_fingerprint(split.features, split.frame[["is_fraud", "is_anomaly"]]),
            "split_strategy": "vendor-disjoint: SHA-256(vendor_id) % 10 -> train 0-5, validation 6-7, test 8-9",
        },
        "splits": split.summary(),
        "classifier": {
            "train": classifier_report(transformed_train, train_fraud),
            "validation": classifier_report(transformed_validation, validation_fraud),
            "test": classifier_report(transformed_test, test_fraud),
        },
        "anomaly": {
            "train": anomaly_report(transformed_train, train_anomaly),
            "train_normal": anomaly_report(normal_train, np.zeros(len(normal_train), dtype=int)),
            "validation": anomaly_report(transformed_validation, split.frame.iloc[split.splits["validation"]]["is_anomaly"].to_numpy(dtype=int)),
            "test": anomaly_report(transformed_test, test_anomaly),
        },
        "notes": [
            "Metrics come from synthetic data and do not measure real-world fraud detection accuracy.",
            "Anomaly scores are unsupervised distance-to-normal scores, not fraud probabilities.",
            "The classifier threshold was chosen on the validation split (best F1).",
        ],
    }

    importances = classifier.feature_importances(FEATURE_COLUMNS)
    metadata: dict[str, Any] = {
        "feature_columns": FEATURE_COLUMNS,
        "feature_contract_version": 1,
        "seed": seed,
        "classifier": classifier.metadata(),
        "anomaly": anomaly.metadata(),
        "splits": split.summary(),
        "training_rows": int(len(train_features)),
        "dataset_fingerprint": metrics["dataset"]["dataset_fingerprint"],
        "scenario_counts": dataset.scenario_counts,
        "label_definition": {
            "fraud": "synthetic scenarios: duplicate_invoice, abnormal_amount, unusual_vendor_behavior, repeated_payment",
            "anomaly": "all non-normal scenarios, including PO mismatch, price increase and profile change",
        },
        "disclaimer": "Synthetic training data. Not validated for real-world fraud detection.",
    }

    version = next_version(root, model_name)
    run = save_run(
        root,
        model_name=model_name,
        version=version,
        preprocessor=preprocessor,
        classifier=classifier,
        anomaly=anomaly,
        metadata=metadata,
        metrics=metrics,
        feature_importance=importances,
    )
    return TrainingOutcome(run=run, metrics=metrics, dataset=dataset)
