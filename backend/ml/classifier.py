"""Random Forest fraud classifier with a validation-selected threshold."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import RandomForestClassifier

from ml.config import CLASSIFIER_PARAMETERS, DEFAULT_FRAUD_THRESHOLD, SEED


@dataclass
class FraudClassifier:
    estimator: RandomForestClassifier
    threshold: float

    @classmethod
    def fit(
        cls,
        features: np.ndarray,
        labels: np.ndarray,
        *,
        seed: int = SEED,
        threshold: float = DEFAULT_FRAUD_THRESHOLD,
    ) -> "FraudClassifier":
        if len(np.unique(labels)) < 2:
            raise ValueError("The fraud classifier needs both positive and negative rows in the training split.")
        estimator = RandomForestClassifier(random_state=seed, **CLASSIFIER_PARAMETERS)
        estimator.fit(features, labels)
        return cls(estimator=estimator, threshold=float(threshold))

    def probabilities(self, features: np.ndarray) -> np.ndarray:
        return self.estimator.predict_proba(features)[:, 1]

    def predict(self, features: np.ndarray) -> np.ndarray:
        return (self.probabilities(features) >= self.threshold).astype(int)

    def feature_importances(self, feature_names: list[str]) -> list[dict[str, object]]:
        importances = self.estimator.feature_importances_
        order = np.argsort(importances)[::-1]
        return [
            {"feature": feature_names[int(index)], "importance": round(float(importances[index]), 6)}
            for index in order
        ]

    def metadata(self) -> dict[str, object]:
        return {
            "algorithm": "RandomForestClassifier",
            "parameters": CLASSIFIER_PARAMETERS,
            "decision_threshold": round(self.threshold, 4),
            "probability_meaning": "Estimated probability that the synthetic record is a fraud scenario.",
        }
