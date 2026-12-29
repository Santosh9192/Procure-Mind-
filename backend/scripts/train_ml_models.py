"""Train the procurement fraud classifier and anomaly detector.

Usage (from backend/):

    .venv/Scripts/python.exe scripts/train_ml_models.py
    .venv/Scripts/python.exe scripts/train_ml_models.py --seed 42 --months 18 --vendors 64
    .venv/Scripts/python.exe scripts/train_ml_models.py --no-register

The same seed and dataset size always produce the same split and models.
Artifacts go to backend/artifacts/<model>/vN/ unless --output is given.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.config import MODEL_NAME, SEED, default_artifact_root  # noqa: E402
from ml.pipeline import train_model  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Train ProcureMind ML models on synthetic data.")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--months", type=int, default=None)
    parser.add_argument("--vendors", type=int, default=None)
    parser.add_argument("--output", type=Path, default=default_artifact_root())
    parser.add_argument("--no-register", action="store_true", help="Do not write a row to ml_model_versions.")
    args = parser.parse_args()

    outcome = train_model(
        artifact_root=args.output,
        seed=args.seed,
        months=args.months,
        vendor_count=args.vendors,
    )
    print(f"Model {MODEL_NAME} {outcome.version} saved to {outcome.artifact_path}")
    print("Splits:")
    print(json.dumps(outcome.metrics["splits"], indent=2))
    print("Classifier test metrics:")
    print(json.dumps(outcome.metrics["classifier"]["test"], indent=2))
    print("Anomaly test metrics:")
    print(json.dumps(outcome.metrics["anomaly"]["test"], indent=2))

    if not args.no_register:
        from app.db.session import session_scope
        from app.services import ml_service

        with session_scope() as db:
            row = ml_service.register_model_run(db, outcome=outcome)
            print(f"Registered model version {row.version} (active={row.is_active})")
    print("Reminder: metrics come from synthetic data, not real-world fraud detection.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
