"""Measure ML inference latency and memory, and optional API latency.

Usage (from backend/, with the virtualenv active):

    python scripts/benchmark_performance.py
    python scripts/benchmark_performance.py --api http://127.0.0.1:8000 --token <jwt>

The API part measures GET latency for a few read endpoints. It needs a running
server and a valid access token.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.config import FEATURE_COLUMNS  # noqa: E402
from ml.inference import ModelBundle  # noqa: E402

DEFAULT_ARTIFACT = ROOT / "artifacts" / "procurement_risk" / "v1"


def _sample_rows(count: int) -> list[dict[str, float]]:
    import random

    random.seed(7)
    return [
        {column: random.uniform(0, 1000) for column in FEATURE_COLUMNS}
        for _ in range(count)
    ]


def _timed(callable_, repeats: int = 5) -> dict[str, float]:
    durations: list[float] = []
    for _ in range(repeats):
        started = time.perf_counter()
        callable_()
        durations.append((time.perf_counter() - started) * 1000)
    return {
        "min_ms": round(min(durations), 3),
        "median_ms": round(statistics.median(durations), 3),
        "max_ms": round(max(durations), 3),
    }


def benchmark_ml(artifact: Path) -> dict:
    process = psutil.Process()
    before_mb = process.memory_info().rss / (1024 * 1024)
    load_started = time.perf_counter()
    bundle = ModelBundle.load(artifact)
    load_ms = (time.perf_counter() - load_started) * 1000
    after_mb = process.memory_info().rss / (1024 * 1024)

    results = {
        "artifact": str(artifact),
        "cold_load_ms": round(load_ms, 2),
        "rss_before_mb": round(before_mb, 1),
        "rss_after_load_mb": round(after_mb, 1),
    }
    for count in (1, 100, 1000):
        rows = _sample_rows(count)
        stats = _timed(lambda: bundle.score_many(rows), repeats=5 if count < 1000 else 3)
        stats["rows"] = count
        stats["per_row_ms"] = round(stats["median_ms"] / count, 4)
        results[f"score_{count}"] = stats
    results["rss_peak_mb"] = round(process.memory_info().rss / (1024 * 1024), 1)
    return results


def benchmark_api(base_url: str, token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    paths = [
        "/api/v1/health/ready",
        "/api/v1/dashboard/overview",
        "/api/v1/vendors?limit=20",
        "/api/v1/invoices?limit=20",
        "/api/v1/risk/alerts?limit=20",
    ]
    output: dict[str, dict] = {}
    with httpx.Client(base_url=base_url, headers=headers, timeout=30.0) as client:
        for path in paths:
            durations: list[float] = []
            status_code = None
            for _ in range(5):
                started = time.perf_counter()
                response = client.get(path)
                durations.append((time.perf_counter() - started) * 1000)
                status_code = response.status_code
            output[path] = {
                "status": status_code,
                "median_ms": round(statistics.median(durations), 1),
                "max_ms": round(max(durations), 1),
            }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=DEFAULT_ARTIFACT)
    parser.add_argument("--api", default="")
    parser.add_argument("--token", default="")
    args = parser.parse_args()

    report: dict = {"ml": benchmark_ml(args.artifact)}
    if args.api and args.token:
        report["api"] = benchmark_api(args.api, args.token)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
