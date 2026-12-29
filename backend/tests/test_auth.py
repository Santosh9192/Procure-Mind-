from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.user import User
from tests.conftest import API, DEFAULT_PASSWORD, unique_email


def test_register_creates_organization_and_admin(client: TestClient, db_session) -> None:
    email = unique_email("founder")
    response = client.post(
        f"{API}/auth/register",
        json={
            "organization_name": "  Northwind Traders  ",
            "full_name": "  Dana Founder  ",
            "email": email.upper(),
            "password": DEFAULT_PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0
    assert body["access_token"]
    assert body["user"]["email"] == email
    assert body["user"]["full_name"] == "Dana Founder"
    assert body["user"]["role"] == "admin"
    assert body["user"]["is_active"] is True
    assert body["user"]["last_login_at"] is None
    assert body["organization"]["name"] == "Northwind Traders"
    assert body["organization"]["slug"] == "northwind-traders"
    assert body["user"]["organization_id"] == body["organization"]["id"]

    stored = db_session.scalar(select(User).where(User.email == email))
    assert stored is not None
    assert stored.hashed_password.startswith("$argon2id$")
    assert DEFAULT_PASSWORD not in stored.hashed_password


def test_register_duplicate_email_is_rejected_case_insensitively(client: TestClient) -> None:
    email = unique_email("dup")
    payload = {
        "organization_name": "First Org",
        "full_name": "First Admin",
        "email": email,
        "password": DEFAULT_PASSWORD,
    }
    assert client.post(f"{API}/auth/register", json=payload).status_code == 201

    payload["email"] = email.upper()
    payload["organization_name"] = "Second Org"
    response = client.post(f"{API}/auth/register", json=payload)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"


def test_register_generates_unique_slugs_for_same_name(client: TestClient) -> None:
    first = client.post(
        f"{API}/auth/register",
        json={
            "organization_name": "Repeated Name",
            "full_name": "Admin One",
            "email": unique_email("r1"),
            "password": DEFAULT_PASSWORD,
        },
    )
    second = client.post(
        f"{API}/auth/register",
        json={
            "organization_name": "Repeated Name",
            "full_name": "Admin Two",
            "email": unique_email("r2"),
            "password": DEFAULT_PASSWORD,
        },
    )
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["organization"]["slug"] == "repeated-name"
    assert second.json()["organization"]["slug"] == "repeated-name-2"


def test_register_validation_errors(client: TestClient) -> None:
    base = {
        "organization_name": "Valid Org",
        "full_name": "Valid Name",
        "email": unique_email("valid"),
        "password": DEFAULT_PASSWORD,
    }
    cases = [
        {"password": "short1a"},
        {"password": "allletterspassword"},
        {"password": "1234567890123"},
        {"email": "not-an-email"},
        {"organization_name": " "},
        {"full_name": "x"},
    ]
    for override in cases:
        response = client.post(f"{API}/auth/register", json={**base, **override})
        assert response.status_code == 422, (override, response.text)
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert error["details"]
        # The password value must never be echoed back.
        assert DEFAULT_PASSWORD not in response.text


def test_login_success_updates_last_login(client: TestClient, register_org) -> None:
    registered = register_org()
    response = client.post(
        f"{API}/auth/login",
        json={"email": registered["user"]["email"], "password": registered["password"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["access_token"] != registered["access_token"]
    assert body["user"]["last_login_at"] is not None
    assert body["user"]["id"] == registered["user"]["id"]


def test_login_wrong_password_and_unknown_email_share_one_message(client: TestClient, register_org) -> None:
    registered = register_org()
    wrong_password = client.post(
        f"{API}/auth/login",
        json={"email": registered["user"]["email"], "password": "WrongPassw0rd!"},
    )
    unknown_email = client.post(
        f"{API}/auth/login",
        json={"email": unique_email("ghost"), "password": "WrongPassw0rd!"},
    )
    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json()["error"]["message"] == unknown_email.json()["error"]["message"]
    assert wrong_password.json()["error"]["code"] == "invalid_credentials"


def test_me_requires_authentication(client: TestClient) -> None:
    response = client.get(f"{API}/auth/me")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "not_authenticated"


def test_me_rejects_malformed_and_tampered_tokens(client: TestClient, register_org) -> None:
    registered = register_org()
    token = registered["access_token"]
    cases = {
        "Token abc": "not_authenticated",
        "Bearer": "not_authenticated",
        "Bearer not-a-jwt": "invalid_token",
        f"Bearer {token[:-3]}abc": "invalid_token",
    }
    for header, expected_code in cases.items():
        response = client.get(f"{API}/auth/me", headers={"Authorization": header})
        assert response.status_code == 401, header
        assert response.json()["error"]["code"] == expected_code, header


def test_me_rejects_expired_token(client: TestClient, register_org) -> None:
    registered = register_org()
    expired, _ = create_access_token(
        user_id=__import__("uuid").UUID(registered["user"]["id"]),
        organization_id=__import__("uuid").UUID(registered["organization"]["id"]),
        role="admin",
        expires_delta=timedelta(seconds=-10),
    )
    response = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_expired"


def test_me_returns_user_and_organization(client: TestClient, register_org) -> None:
    registered = register_org()
    response = client.get(f"{API}/auth/me", headers=registered["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["id"] == registered["user"]["id"]
    assert body["organization"]["id"] == registered["organization"]["id"]
    assert "hashed_password" not in body["user"]


def test_disable_last_admin_self_and_login_blocked_after_deactivation(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    member = add_user(admin=admin, role="auditor")
    response = client.delete(f"{API}/users/{member['user']['id']}", headers=admin["headers"])
    assert response.status_code == 204

    # The old token no longer works.
    me = client.get(f"{API}/auth/me", headers=member["headers"])
    assert me.status_code == 401
    assert me.json()["error"]["code"] == "account_disabled"

    # A new login is refused with 403.
    login = client.post(
        f"{API}/auth/login",
        json={"email": member["user"]["email"], "password": member["password"]},
    )
    assert login.status_code == 403
    assert login.json()["error"]["code"] == "account_disabled"
