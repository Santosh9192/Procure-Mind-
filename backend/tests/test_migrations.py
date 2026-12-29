"""Verify the Alembic migrations against a scratch PostgreSQL database."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from tests.conftest import TEST_DATABASE_URL

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRATCH_DB = "procuremind_migration_test"

EXPECTED_TABLES = {
    "organizations",
    "users",
    "vendors",
    "purchase_orders",
    "purchase_order_items",
    "invoices",
    "invoice_items",
    "transactions",
    "risk_alerts",
    "investigations",
    "evidence",
    "documents",
    "document_chunks",
    "approvals",
    "reports",
    "audit_logs",
    "model_runs",
    "risk_rules",
    "vendor_profile_changes",
    "ml_model_versions",
    "knowledge_documents",
    "knowledge_chunks",
    "investigation_runs",
    "investigation_steps",
}


def _run_alembic(database_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.fixture()
def scratch_database():
    test_url = make_url(TEST_DATABASE_URL)
    admin_engine = create_engine(test_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    scratch_url = test_url.set(database=SCRATCH_DB)
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{SCRATCH_DB}"'))
    except Exception as exc:  # pragma: no cover - depends on server permissions
        admin_engine.dispose()
        pytest.skip(f"Cannot create scratch database: {exc}")

    try:
        yield scratch_url.render_as_string(hide_password=False)
    finally:
        with admin_engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DB}" WITH (FORCE)'))
        admin_engine.dispose()


def test_upgrade_and_downgrade_on_empty_database(scratch_database: str) -> None:
    upgrade = _run_alembic(scratch_database, "upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr

    engine = create_engine(scratch_database)
    try:
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES <= tables
        assert "alembic_version" in tables
        with engine.connect() as connection:
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == "0006_production_indexes"

        # The models and the migrated schema must match.
        check = _run_alembic(scratch_database, "check")
        assert check.returncode == 0, check.stdout + check.stderr

        downgrade = _run_alembic(scratch_database, "downgrade", "base")
        assert downgrade.returncode == 0, downgrade.stderr
        # Alembic keeps its bookkeeping table; every application table must be gone.
        remaining = set(inspect(engine).get_table_names())
        assert remaining <= {"alembic_version"}
    finally:
        engine.dispose()
