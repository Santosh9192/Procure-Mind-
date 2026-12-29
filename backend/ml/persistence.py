"""Joblib persistence and model version tracking on disk."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib

_VERSION_PATTERN = re.compile(r"^v(\d+)$")


@dataclass(frozen=True)
class SavedRun:
    model_name: str
    version: str
    artifact_path: Path
    metadata: dict[str, Any]
    metrics: dict[str, Any]


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str), encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def next_version(root: Path, model_name: str) -> str:
    directory = root / model_name
    if not directory.exists():
        return "v1"
    versions = [
        int(match.group(1))
        for child in directory.iterdir()
        if child.is_dir() and (match := _VERSION_PATTERN.match(child.name))
    ]
    return f"v{max(versions, default=0) + 1}"


def list_versions(root: Path, model_name: str) -> list[str]:
    directory = root / model_name
    if not directory.exists():
        return []
    versions = [
        (int(match.group(1)), child.name)
        for child in directory.iterdir()
        if child.is_dir() and (match := _VERSION_PATTERN.match(child.name))
    ]
    return [name for _, name in sorted(versions)]


def save_run(
    root: Path,
    *,
    model_name: str,
    version: str,
    preprocessor: Any,
    classifier: Any,
    anomaly: Any,
    metadata: dict[str, Any],
    metrics: dict[str, Any],
    feature_importance: list[dict[str, Any]],
) -> SavedRun:
    artifact_path = root / model_name / version
    artifact_path.mkdir(parents=True, exist_ok=True)
    joblib.dump({"pipeline": preprocessor}, artifact_path / "preprocessor.joblib")
    joblib.dump({"classifier": classifier}, artifact_path / "classifier.joblib")
    joblib.dump({"anomaly": anomaly}, artifact_path / "anomaly.joblib")
    full_metadata = {
        **metadata,
        "model_name": model_name,
        "version": version,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "artifact_files": ["preprocessor.joblib", "classifier.joblib", "anomaly.joblib"],
    }
    write_json(artifact_path / "metadata.json", full_metadata)
    write_json(artifact_path / "metrics.json", metrics)
    write_json(artifact_path / "feature_importance.json", {"features": feature_importance})
    return SavedRun(model_name=model_name, version=version, artifact_path=artifact_path, metadata=full_metadata, metrics=metrics)


def load_run(artifact_path: Path) -> dict[str, Any]:
    artifact_path = Path(artifact_path)
    metadata = read_json(artifact_path / "metadata.json")
    metrics = read_json(artifact_path / "metrics.json")
    importances = read_json(artifact_path / "feature_importance.json").get("features", [])
    return {
        "metadata": metadata,
        "metrics": metrics,
        "feature_importance": importances,
        "preprocessor": joblib.load(artifact_path / "preprocessor.joblib")["pipeline"],
        "classifier": joblib.load(artifact_path / "classifier.joblib")["classifier"],
        "anomaly": joblib.load(artifact_path / "anomaly.joblib")["anomaly"],
    }
