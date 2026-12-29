"""Dataset splitting and preprocessing.

Splits are grouped by vendor. A vendor appears in exactly one of the training,
validation or test sets, and the grouping is stable across runs. This prevents
the same vendor's behaviour leaking between splits.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ml.config import SEED
from ml.features import feature_frame


def vendor_group(vendor_id: str) -> int:
    """Stable vendor group 0-9 from a SHA-256 hash (independent of Python hash salts)."""
    digest = hashlib.sha256(str(vendor_id).encode("utf-8")).digest()
    return digest[0] % 10


SPLIT_GROUPS: dict[str, set[int]] = {
    "train": {0, 1, 2, 3, 4, 5},
    "validation": {6, 7},
    "test": {8, 9},
}


@dataclass
class SplitDataset:
    frame: pd.DataFrame
    features: pd.DataFrame
    splits: dict[str, np.ndarray]

    def subset(self, name: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        index = self.splits[name]
        frame = self.frame.iloc[index]
        return (
            self.features.iloc[index].to_numpy(dtype=float),
            frame["is_fraud"].to_numpy(dtype=int),
            frame["is_anomaly"].to_numpy(dtype=int),
            frame["vendor_id"].to_numpy(),
        )

    def summary(self) -> dict[str, dict[str, float]]:
        result: dict[str, dict[str, float]] = {}
        for name, index in self.splits.items():
            frame = self.frame.iloc[index]
            result[name] = {
                "rows": int(len(frame)),
                "vendors": int(frame["vendor_id"].nunique()),
                "fraud_rows": int(frame["is_fraud"].sum()),
                "anomaly_rows": int(frame["is_anomaly"].sum()),
                "fraud_rate": round(float(frame["is_fraud"].mean()) if len(frame) else 0.0, 6),
                "anomaly_rate": round(float(frame["is_anomaly"].mean()) if len(frame) else 0.0, 6),
                "date_from": frame["invoice_date"].min().date().isoformat() if len(frame) else None,
                "date_to": frame["invoice_date"].max().date().isoformat() if len(frame) else None,
            }
        return result


def split_dataset(frame: pd.DataFrame) -> SplitDataset:
    """Assign rows to vendor-disjoint train/validation/test splits."""
    groups = frame["vendor_id"].map(vendor_group).to_numpy()
    splits: dict[str, np.ndarray] = {}
    for name, group_ids in SPLIT_GROUPS.items():
        mask = np.isin(groups, list(group_ids))
        splits[name] = np.flatnonzero(mask)
    if len(splits["train"]) == 0 or len(splits["validation"]) == 0 or len(splits["test"]) == 0:
        raise ValueError("Vendor grouping produced an empty split; use more vendors.")
    features = feature_frame(frame)
    return SplitDataset(frame=frame.reset_index(drop=True), features=features.reset_index(drop=True), splits=splits)


def build_preprocessor(*, seed: int = SEED) -> Pipeline:
    """Median imputation then scaling. Fitted on the training split only."""
    return Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median", add_indicator=False)),
            ("scaler", StandardScaler()),
        ]
    )


def dataset_fingerprint(features: pd.DataFrame, labels: pd.DataFrame) -> str:
    """Content fingerprint of the model inputs, used for reproducibility checks."""
    hasher = hashlib.sha256()
    hasher.update(np.round(features.to_numpy(dtype=float), 6).tobytes())
    hasher.update(labels.to_numpy(dtype=np.int64).tobytes())
    return hasher.hexdigest()
