"""Load a persisted model version and score transaction features."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.config import FEATURE_COLUMNS, RISK_DISCLAIMER, RISK_LEVELS
from ml.persistence import load_run

_ANOMALY_LEVELS: list[tuple[float, str]] = [(80.0, "critical"), (60.0, "high"), (40.0, "medium"), (0.0, "low")]


def _level(value: float, levels: list[tuple[float, str]]) -> str:
    for minimum, name in levels:
        if value >= minimum:
            return name
    return levels[-1][1]


def _severity_rank(name: str) -> int:
    order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    return order.get(name, 0)


@dataclass
class ModelBundle:
    artifact_path: Path
    metadata: dict[str, Any]
    metrics: dict[str, Any]
    feature_importance: list[dict[str, Any]]
    preprocessor: Any
    classifier: Any
    anomaly: Any

    @property
    def feature_columns(self) -> list[str]:
        return list(self.metadata.get("feature_columns") or FEATURE_COLUMNS)

    @classmethod
    def load(cls, artifact_path: Path | str) -> "ModelBundle":
        path = Path(artifact_path)
        if not (path / "metadata.json").exists():
            raise FileNotFoundError(f"No saved model at {path}")
        payload = load_run(path)
        return cls(
            artifact_path=path,
            metadata=payload["metadata"],
            metrics=payload["metrics"],
            feature_importance=payload["feature_importance"],
            preprocessor=payload["preprocessor"],
            classifier=payload["classifier"],
            anomaly=payload["anomaly"],
        )

    def score_many(self, rows: list[dict[str, float]]) -> list[dict[str, Any]]:
        if not rows:
            return []
        frame = pd.DataFrame([{column: row.get(column, np.nan) for column in self.feature_columns} for row in rows])
        frame = frame.astype(float).replace([np.inf, -np.inf], np.nan)
        transformed = self.preprocessor.transform(frame.to_numpy(dtype=float))
        probabilities = self.classifier.probabilities(transformed)
        raw_anomaly = self.anomaly.estimator.decision_function(transformed)
        anomaly_scores = self.anomaly.score(transformed)
        importances = {item["feature"]: item["importance"] for item in self.feature_importance}
        results = []
        for index, row in enumerate(rows):
            probability = float(probabilities[index])
            anomaly_score = float(anomaly_scores[index])
            classifier_level = _level(probability * 100, [(80, "critical"), (60, "high"), (35, "medium"), (0, "low")])
            anomaly_level = _level(anomaly_score, _ANOMALY_LEVELS)
            risk_level = max([classifier_level, anomaly_level], key=_severity_rank)
            contributions = []
            for position, column in enumerate(self.feature_columns):
                value = frame.iloc[index, position]
                importance = importances.get(column, 0.0)
                contribution = abs(float(transformed[index, position])) * importance
                contributions.append(
                    {
                        "feature": column,
                        "value": None if pd.isna(value) else round(float(value), 6),
                        "contribution": round(float(contribution), 6),
                        "importance": importance,
                    }
                )
            contributions.sort(key=lambda item: item["contribution"], reverse=True)
            results.append(
                {
                    "model": {
                        "name": self.metadata.get("model_name"),
                        "version": self.metadata.get("version"),
                        "algorithm": self.metadata.get("classifier", {}).get("algorithm"),
                        "trained_at": self.metadata.get("saved_at"),
                        "dataset_fingerprint": self.metadata.get("dataset_fingerprint"),
                    },
                    "anomaly": {
                        "score": round(anomaly_score, 2),
                        "raw_score": round(float(raw_anomaly[index]), 6),
                        "threshold": round(float(self.anomaly.anomaly_threshold), 2),
                        "is_anomaly": bool(anomaly_score >= self.anomaly.anomaly_threshold),
                        "method": "IsolationForest",
                        "meaning": "Unsupervised distance from normal behaviour, scaled 0-100. Not a fraud probability.",
                    },
                    "fraud": {
                        "probability": round(probability, 4),
                        "threshold": round(float(self.classifier.threshold), 4),
                        "is_fraud": bool(probability >= self.classifier.threshold),
                        "method": "RandomForestClassifier",
                        "meaning": "Supervised probability learned from labelled synthetic scenarios.",
                    },
                    "risk_level": risk_level,
                    "top_factors": contributions[:5],
                    "disclaimer": RISK_DISCLAIMER,
                }
            )
        return results

    def score(self, row: dict[str, float]) -> dict[str, Any]:
        return self.score_many([row])[0]


@lru_cache(maxsize=8)
def _load_cached(path: str, mtime: float) -> ModelBundle:
    return ModelBundle.load(path)


def load_bundle(artifact_path: Path | str) -> ModelBundle:
    """Load and cache a model bundle. The cache key includes the metadata mtime."""
    path = Path(artifact_path)
    metadata_file = path / "metadata.json"
    mtime = metadata_file.stat().st_mtime if metadata_file.exists() else 0.0
    return _load_cached(str(path.resolve()), mtime)
