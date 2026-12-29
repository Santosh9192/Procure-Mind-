"""Isolation Forest anomaly detection.

The Isolation Forest is trained on normal training transactions only. It
produces a raw decision score (higher = more normal) and a normalised anomaly
score from 0 to 100. This score is not a fraud probability: it says how far a
transaction is from the learned normal behaviour.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from sklearn.ensemble import IsolationForest

from ml.config import ANOMALY_PARAMETERS, DEFAULT_ANOMALY_QUANTILE, SEED


@dataclass
class AnomalyDetector:
    estimator: IsolationForest
    raw_min: float
    raw_max: float
    raw_threshold: float
    anomaly_threshold: float
    contamination: float
    quantile: float

    @classmethod
    def fit(
        cls,
        features: np.ndarray,
        *,
        seed: int = SEED,
        contamination: float = ANOMALY_PARAMETERS["contamination"],
        quantile: float = DEFAULT_ANOMALY_QUANTILE,
    ) -> "AnomalyDetector":
        parameters = {**ANOMALY_PARAMETERS, "contamination": contamination}
        estimator = IsolationForest(random_state=seed, **parameters)
        estimator.fit(features)
        raw_scores = estimator.decision_function(features)
        raw_min = float(np.min(raw_scores))
        raw_max = float(np.max(raw_scores))
        raw_threshold = float(np.quantile(raw_scores, 1 - quantile))
        detector = cls(
            estimator=estimator,
            raw_min=raw_min,
            raw_max=max(raw_max, raw_min + 1e-9),
            raw_threshold=raw_threshold,
            anomaly_threshold=0.0,
            contamination=float(contamination),
            quantile=float(quantile),
        )
        detector.anomaly_threshold = float(detector.raw_to_score(raw_threshold))
        return detector

    def calibrate(self, anomaly_scores: np.ndarray, labels: np.ndarray) -> float:
        """Choose the flagging threshold that maximises F1 on validation data.

        Only the threshold uses labels; the Isolation Forest itself is still
        trained on unlabelled normal transactions.
        """
        from sklearn.metrics import f1_score

        labels = np.asarray(labels, dtype=int)
        scores = np.asarray(anomaly_scores, dtype=float)
        if len(np.unique(labels)) < 2:
            return float(self.anomaly_threshold)
        candidates = np.unique(np.round(np.concatenate([scores, np.linspace(0, 100, 41)]), 4))
        best, best_f1 = float(self.anomaly_threshold), -1.0
        for threshold in candidates:
            f1 = f1_score(labels, (scores >= threshold).astype(int), zero_division=0)
            if f1 > best_f1:
                best, best_f1 = float(threshold), float(f1)
        self.anomaly_threshold = best
        return best

    def raw_to_score(self, raw: float | np.ndarray) -> float | np.ndarray:
        scaled = 100.0 * (self.raw_max - np.asarray(raw, dtype=float)) / (self.raw_max - self.raw_min)
        return np.clip(scaled, 0.0, 100.0)

    def score(self, features: np.ndarray) -> np.ndarray:
        return self.raw_to_score(self.estimator.decision_function(features))

    def is_anomaly(self, features: np.ndarray) -> np.ndarray:
        return self.score(features) >= self.anomaly_threshold

    def metadata(self) -> dict[str, object]:
        return {
            "algorithm": "IsolationForest",
            "parameters": {**ANOMALY_PARAMETERS, "contamination": self.contamination},
            "raw_score_min": self.raw_min,
            "raw_score_max": self.raw_max,
            "raw_threshold": self.raw_threshold,
            "anomaly_threshold": round(self.anomaly_threshold, 4),
            "threshold_quantile": self.quantile,
            "score_meaning": "0 = most normal, 100 = most unusual. Not a fraud probability.",
        }

    def to_state(self) -> dict[str, object]:
        state = asdict(self)
        state["estimator"] = self.estimator
        return state


def load_detector(state: dict[str, object]) -> AnomalyDetector:
    return AnomalyDetector(**state)  # type: ignore[arg-type]
