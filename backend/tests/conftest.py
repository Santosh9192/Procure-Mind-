"""Shared pytest fixtures.

Environment variables are set BEFORE the application is imported, so the
application engine points at the test database, never the development one.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager

import pytest

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5433/procuremind_test"
)
_TEST_STORAGE_DIR = tempfile.mkdtemp(prefix="procuremind-test-storage-")

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-only-jwt-secret-key-4f1c2a3b5d6e7f8091a2b3c4d5e6f708192a3b4c"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "15"
os.environ["LOG_LEVEL"] = "ERROR"
os.environ["LOG_JSON"] = "true"
os.environ["STORAGE_DIR"] = _TEST_STORAGE_DIR
os.environ["LLM_ENABLED"] = "false"
# The suite makes many login requests from one client address. Rate limiting is
# covered separately in test_security.py with explicit limits.
os.environ["RATE_LIMIT_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.base import Base  # noqa: E402
from app.db.session import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import processing as processing_module  # noqa: E402

API = "/api/v1"
DEFAULT_PASSWORD = "Str0ngPassw0rd!"
DEFAULT_DOC_TYPES = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}


@pytest.fixture(scope="session", autouse=True)
def _database_schema() -> Generator[None, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    shutil.rmtree(_TEST_STORAGE_DIR, ignore_errors=True)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """One session on a connection whose outer transaction is rolled back."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
        autoflush=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def client(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    @contextmanager
    def _inline_session_scope():
        # Background tasks run in the same session so the test transaction sees their writes.
        yield db_session

    monkeypatch.setattr(processing_module, "session_scope", _inline_session_scope)
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}@example.com"


@pytest.fixture()
def register_org(client: TestClient) -> Callable[..., dict]:
    """Register a new organization + admin and return token, headers and payload."""

    def _register(
        *,
        organization_name: str = "Acme Procurement",
        full_name: str = "Admin User",
        email: str | None = None,
        password: str = DEFAULT_PASSWORD,
    ) -> dict:
        payload = {
            "organization_name": organization_name,
            "full_name": full_name,
            "email": email or unique_email("admin"),
            "password": password,
        }
        response = client.post(f"{API}/auth/register", json=payload)
        assert response.status_code == 201, response.text
        data = response.json()
        data["headers"] = {"Authorization": f"Bearer {data['access_token']}"}
        data["password"] = password
        return data

    return _register


@pytest.fixture()
def add_user(client: TestClient) -> Callable[..., dict]:
    """Create a user in an admin's organization and log in as that user."""

    def _add(
        *,
        admin: dict,
        role: str,
        email: str | None = None,
        full_name: str = "Team Member",
        password: str = DEFAULT_PASSWORD,
    ) -> dict:
        user_email = email or unique_email(role)
        response = client.post(
            f"{API}/users",
            json={"full_name": full_name, "email": user_email, "password": password, "role": role},
            headers=admin["headers"],
        )
        assert response.status_code == 201, response.text
        login = client.post(f"{API}/auth/login", json={"email": user_email, "password": password})
        assert login.status_code == 200, login.text
        data = login.json()
        data["headers"] = {"Authorization": f"Bearer {data['access_token']}"}
        data["password"] = password
        return data

    return _add


@pytest.fixture()
def create_vendor(client: TestClient) -> Callable[..., dict]:
    """Create a vendor that matches the default synthetic invoice sample."""

    def _create(actor: dict, **overrides) -> dict:
        payload = {
            "name": "Acme Industrial Supplies Inc.",
            "code": f"V-{uuid.uuid4().hex[:6].upper()}",
            "tax_id": "US-94-1234567",
            "contact_email": "ap@acme.example.com",
            "country": "US",
            "bank_name": "First National Bank",
            "bank_account": "123456789012",
            "status": "active",
        }
        payload.update(overrides)
        response = client.post(f"{API}/vendors", json=payload, headers=actor["headers"])
        assert response.status_code == 201, response.text
        return response.json()

    return _create


@pytest.fixture()
def create_po(client: TestClient) -> Callable[..., dict]:
    """Create a purchase order matching the default synthetic invoice sample (total 550.00)."""

    def _create(actor: dict, vendor_id: str, **overrides) -> dict:
        payload = {
            "po_number": "PO-2026-1001",
            "vendor_id": vendor_id,
            "issue_date": "2026-03-01",
            "currency": "USD",
            "tax_amount": "50.00",
            "items": [
                {"description": "Industrial Bearings", "quantity": "10", "unit_price": "25.00"},
                {"description": "Steel Fasteners Kit", "quantity": "20", "unit_price": "12.50"},
            ],
        }
        payload.update(overrides)
        response = client.post(f"{API}/purchase-orders", json=payload, headers=actor["headers"])
        assert response.status_code == 201, response.text
        return response.json()

    return _create


@pytest.fixture(scope="session")
def trained_model_outcome(tmp_path_factory):
    """Train one small model for the whole test session (deterministic seed)."""
    from ml.pipeline import train_model

    root = tmp_path_factory.mktemp("ml-artifacts")
    return train_model(artifact_root=root, vendor_count=28, months=12, seed=42)


@pytest.fixture()
def trained_model(db_session: Session, trained_model_outcome):
    """Register the session model in the test transaction and make it active."""
    from app.services import ml_service

    return ml_service.register_model_run(db_session, outcome=trained_model_outcome)


@pytest.fixture()
def knowledge_store(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """Real ChromaDB in a temporary directory, with a deterministic test embedder."""
    from rag import embeddings, vector_store
    from rag.embeddings import HashingEmbedder
    from rag.vector_store import KnowledgeVectorStore

    store = KnowledgeVectorStore(
        persist_dir=tmp_path / "chroma",
        collection_name=f"test_knowledge_{uuid.uuid4().hex}",
        embedding_model="hashing-test-embedder",
    )
    embedder = HashingEmbedder()
    monkeypatch.setattr(embeddings, "get_embedder", lambda: embedder)
    monkeypatch.setattr(vector_store, "get_vector_store", lambda: store)
    return store


@pytest.fixture()
def fake_generator(monkeypatch: pytest.MonkeyPatch):
    """Replace the Ollama call with a deterministic grounded-answer stand-in."""
    from rag import generation
    from tests.rag_helpers import FakeAnswerGenerator

    generator = FakeAnswerGenerator()
    monkeypatch.setattr(generation, "generate_answer", generator)
    return generator


@pytest.fixture()
def hallucinating_generator(monkeypatch: pytest.MonkeyPatch):
    from rag import generation
    from tests.rag_helpers import HallucinatingAnswerGenerator

    generator = HallucinatingAnswerGenerator()
    monkeypatch.setattr(generation, "generate_answer", generator)
    return generator


@pytest.fixture()
def upload_knowledge(client: TestClient) -> Callable[..., tuple[int, dict]]:
    """Upload a multi-page policy PDF to POST /knowledge/upload."""
    from tests.rag_helpers import make_policy_pdf

    def _upload(
        actor: dict,
        pages: list[str],
        *,
        category: str = "procurement_policy",
        title: str = "Procurement Policy",
        filename: str = "policy.pdf",
    ) -> tuple[int, dict]:
        files = {"file": (filename, make_policy_pdf(pages), "application/pdf")}
        data = {"category": category, "title": title}
        response = client.post(
            f"{API}/knowledge/upload", files=files, data=data, headers=actor["headers"]
        )
        body = response.json() if response.content else {}
        return response.status_code, body

    return _upload


@pytest.fixture()
def upload_invoice(client: TestClient) -> Callable[..., tuple[int, dict]]:
    """Upload a file to POST /invoices/upload and return (status_code, json)."""

    def _upload(actor: dict, data: bytes, filename: str = "invoice.pdf", content_type: str | None = None):
        extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if content_type is None:
            content_type = DEFAULT_DOC_TYPES.get(extension, "application/octet-stream")
        files = {"file": (filename, data, content_type)}
        response = client.post(f"{API}/invoices/upload", files=files, headers=actor["headers"])
        body = response.json() if response.content else {}
        return response.status_code, body

    return _upload
