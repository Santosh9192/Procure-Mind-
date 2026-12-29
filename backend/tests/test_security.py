"""Security regression tests: limits, headers, CORS, input safety and config."""

from __future__ import annotations

import threading

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.llm import concurrency
from app.middleware.rate_limit import Limit, RateLimitMiddleware, _MemoryStore
from app.utils.synthetic import SyntheticInvoice, make_text_pdf
from tests.conftest import API


def _stub_app(*, general: Limit, auth: Limit) -> TestClient:
    app = FastAPI()

    @app.get("/api/v1/ping")
    def ping() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/v1/auth/login")
    def login() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v1/health/live")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.add_middleware(
        RateLimitMiddleware,
        enabled=True,
        general=general,
        auth=auth,
        store=_MemoryStore(),
    )
    return TestClient(app)


def test_general_rate_limit_returns_429_after_limit() -> None:
    client = _stub_app(general=Limit(requests=2, window_seconds=60), auth=Limit(requests=99, window_seconds=60))
    first = client.get("/api/v1/ping")
    second = client.get("/api/v1/ping")
    blocked = client.get("/api/v1/ping")

    assert first.status_code == 200
    assert second.headers["X-RateLimit-Remaining"] == "0"
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limit_exceeded"
    assert "Retry-After" in blocked.headers


def test_auth_endpoints_use_stricter_limit() -> None:
    client = _stub_app(general=Limit(requests=99, window_seconds=60), auth=Limit(requests=1, window_seconds=60))
    assert client.post("/api/v1/auth/login").status_code == 200
    blocked = client.post("/api/v1/auth/login")
    assert blocked.status_code == 429
    # The general bucket is unaffected by auth traffic.
    assert client.get("/api/v1/ping").status_code == 200


def test_health_probes_are_not_rate_limited() -> None:
    client = _stub_app(general=Limit(requests=1, window_seconds=60), auth=Limit(requests=1, window_seconds=60))
    assert client.get("/api/v1/health/live").status_code == 200
    assert client.get("/api/v1/health/live").status_code == 200


def test_security_headers_are_set(client: TestClient) -> None:
    response = client.get(f"{API}/health/live")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Request-ID"]


def test_cors_allows_only_configured_origins(client: TestClient) -> None:
    allowed = client.options(
        f"{API}/health/live",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client.options(
        f"{API}/health/live",
        headers={
            "Origin": "http://attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None


def test_oversized_request_is_rejected_before_reading(
    client: TestClient, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "max_request_size_mb", 1)
    response = client.post(
        f"{API}/auth/login",
        content=b"x" * (2 * 1024 * 1024),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


def test_sql_injection_text_is_treated_as_data(client: TestClient, register_org, create_vendor) -> None:
    admin = register_org()
    create_vendor(admin, name="Acme Bearings")
    payload = "%27%20OR%201%3D1%20--"

    response = client.get(f"{API}/vendors?search={payload}", headers=admin["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["items"] == []

    # The table survives and normal queries still work.
    check = client.get(f"{API}/vendors?search=Acme", headers=admin["headers"])
    assert check.status_code == 200
    assert check.json()["total"] == 1


def test_pagination_bounds_are_enforced(client: TestClient, register_org) -> None:
    admin = register_org()
    too_large = client.get(f"{API}/vendors?limit=101", headers=admin["headers"])
    zero = client.get(f"{API}/vendors?limit=0", headers=admin["headers"])
    negative_offset = client.get(f"{API}/vendors?offset=-1", headers=admin["headers"])

    assert too_large.status_code == 422
    assert zero.status_code == 422
    assert negative_offset.status_code == 422


def test_upload_filename_cannot_escape_storage(client: TestClient, register_org, upload_invoice) -> None:
    admin = register_org()
    status_code, body = upload_invoice(
        admin, make_text_pdf(SyntheticInvoice()), "..\\..\\..\\evil.pdf"
    )
    assert status_code == 202, body
    assert body["document"]["original_filename"] == "evil.pdf"


def test_production_config_rejects_unsafe_values() -> None:
    safe = Settings(
        environment="production",
        debug=False,
        log_json=True,
        rate_limit_enabled=True,
        cors_origins="https://app.procuremind.example",
        jwt_secret_key="0123456789abcdef0123456789abcdef",
        llm_enabled=False,
        agent_llm_enabled=False,
    )
    assert safe.production_problems() == []

    unsafe = Settings(
        environment="production",
        debug=True,
        log_json=False,
        rate_limit_enabled=False,
        cors_origins="*",
        jwt_secret_key="replace-with-a-random-secret-of-at-least-32-characters",
        llm_enabled=False,
        agent_llm_enabled=False,
    )
    problems = unsafe.production_problems()
    assert len(problems) == 5
    assert any("DEBUG" in problem for problem in problems)
    assert any("JWT_SECRET_KEY" in problem for problem in problems)
    assert any("CORS_ORIGINS" in problem for problem in problems)


def test_document_download_is_org_scoped(client: TestClient, register_org, upload_invoice) -> None:
    owner = register_org()
    status_code, body = upload_invoice(owner, make_text_pdf(SyntheticInvoice()), "invoice.pdf")
    assert status_code == 202, body
    document_id = body["document"]["id"]

    allowed = client.get(f"{API}/documents/{document_id}/file", headers=owner["headers"])
    assert allowed.status_code == 200
    assert allowed.content.startswith(b"%PDF-")
    assert "inline" in allowed.headers["content-disposition"]

    other = register_org(organization_name="Other Organization")
    denied = client.get(f"{API}/documents/{document_id}/file", headers=other["headers"])
    assert denied.status_code == 404


def test_llm_concurrency_limit(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "llm_max_concurrency", 1)
    concurrency._semaphore.cache_clear()
    active = 0
    peak = 0
    lock = threading.Lock()

    def worker() -> None:
        nonlocal active, peak
        with concurrency.llm_slot():
            with lock:
                active += 1
                peak = max(peak, active)
            threading.Event().wait(0.05)
            with lock:
                active -= 1

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert peak == 1
    concurrency._semaphore.cache_clear()


def test_production_checks_are_skipped_in_development() -> None:
    settings = Settings(
        environment="development",
        debug=True,
        jwt_secret_key="replace-with-a-random-secret-of-at-least-32-characters",
        llm_enabled=False,
        agent_llm_enabled=False,
    )
    assert settings.production_problems() == []
