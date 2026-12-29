from fastapi.testclient import TestClient

from tests.conftest import API


def test_liveness_does_not_require_auth(client: TestClient) -> None:
    response = client.get(f"{API}/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_database_ok(client: TestClient) -> None:
    response = client.get(f"{API}/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"] == {"database": "ok"}
    assert body["environment"] == "test"
    assert body["version"]


def test_response_contains_request_id_header(client: TestClient) -> None:
    response = client.get(f"{API}/health/live")
    assert response.headers.get("X-Request-ID")


def test_request_id_header_is_propagated(client: TestClient) -> None:
    response = client.get(f"{API}/health/live", headers={"X-Request-ID": "test-request-id-123"})
    assert response.headers["X-Request-ID"] == "test-request-id-123"


def test_unknown_route_returns_standard_error_envelope(client: TestClient) -> None:
    response = client.get(f"{API}/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["request_id"]


def test_openapi_document_lists_versioned_endpoints(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    document = response.json()
    assert document["info"]["title"] == "ProcureMind API"
    paths = document["paths"]
    assert f"{API}/auth/register" in paths
    assert f"{API}/auth/login" in paths
    assert f"{API}/auth/me" in paths
    assert f"{API}/users" in paths
    assert f"{API}/organizations/current" in paths
    assert f"{API}/audit-logs" in paths
    assert f"{API}/health/live" in paths
    assert f"{API}/health/ready" in paths
    assert document["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"


def test_swagger_ui_is_served(client: TestClient) -> None:
    response = client.get("/docs")
    assert response.status_code == 200
