import uuid

from fastapi.testclient import TestClient

from tests.conftest import API, DEFAULT_PASSWORD, unique_email


def test_admin_creates_user_with_hashed_password(client: TestClient, register_org, db_session) -> None:
    from app.models.user import User
    from sqlalchemy import select

    admin = register_org()
    email = unique_email("created")
    response = client.post(
        f"{API}/users",
        json={"full_name": "  Bea Buyer  ", "email": email.upper(), "password": DEFAULT_PASSWORD, "role": "procurement_manager"},
        headers=admin["headers"],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == email
    assert body["full_name"] == "Bea Buyer"
    assert body["role"] == "procurement_manager"
    assert body["organization_id"] == admin["organization"]["id"]
    assert "password" not in body and "hashed_password" not in body

    stored = db_session.scalar(select(User).where(User.email == email))
    assert stored is not None and stored.hashed_password.startswith("$argon2id$")

    login = client.post(f"{API}/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    assert login.status_code == 200


def test_create_user_duplicate_email_conflict(client: TestClient, register_org) -> None:
    admin = register_org()
    response = client.post(
        f"{API}/users",
        json={
            "full_name": "Duplicate",
            "email": admin["user"]["email"],
            "password": DEFAULT_PASSWORD,
            "role": "auditor",
        },
        headers=admin["headers"],
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"


def test_create_user_validation(client: TestClient, register_org) -> None:
    admin = register_org()
    bad_payloads = [
        {"full_name": "A", "email": unique_email(), "password": DEFAULT_PASSWORD, "role": "auditor"},
        {"full_name": "Valid Name", "email": "bad", "password": DEFAULT_PASSWORD, "role": "auditor"},
        {"full_name": "Valid Name", "email": unique_email(), "password": "weak", "role": "auditor"},
        {"full_name": "Valid Name", "email": unique_email(), "password": DEFAULT_PASSWORD, "role": "superuser"},
    ]
    for payload in bad_payloads:
        response = client.post(f"{API}/users", json=payload, headers=admin["headers"])
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["error"]["code"] == "validation_error"


def test_list_users_pagination_and_order(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    add_user(admin=admin, role="auditor")
    add_user(admin=admin, role="procurement_manager")

    page = client.get(f"{API}/users", params={"limit": 2, "offset": 0}, headers=admin["headers"])
    assert page.status_code == 200
    body = page.json()
    assert body["total"] == 3
    assert body["limit"] == 2 and body["offset"] == 0
    assert len(body["items"]) == 2

    rest = client.get(f"{API}/users", params={"limit": 2, "offset": 2}, headers=admin["headers"])
    assert len(rest.json()["items"]) == 1

    assert client.get(f"{API}/users", params={"limit": 0}, headers=admin["headers"]).status_code == 422
    assert client.get(f"{API}/users", params={"limit": 101}, headers=admin["headers"]).status_code == 422
    assert client.get(f"{API}/users", params={"offset": -1}, headers=admin["headers"]).status_code == 422


def test_get_unknown_user_returns_404(client: TestClient, register_org) -> None:
    admin = register_org()
    response = client.get(f"{API}/users/{uuid.uuid4()}", headers=admin["headers"])
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "user_not_found"


def test_update_user_name_role_and_status(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    member = add_user(admin=admin, role="auditor")

    response = client.patch(
        f"{API}/users/{member['user']['id']}",
        json={"full_name": "Renamed Person", "role": "procurement_manager"},
        headers=admin["headers"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["full_name"] == "Renamed Person"
    assert response.json()["role"] == "procurement_manager"
    assert response.json()["is_active"] is True

    # The new role takes effect immediately for the already issued token.
    denied = client.post(
        f"{API}/users",
        json={"full_name": "No", "email": unique_email(), "password": DEFAULT_PASSWORD, "role": "auditor"},
        headers=member["headers"],
    )
    assert denied.status_code == 403


def test_update_user_validation(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    member = add_user(admin=admin, role="auditor")
    user_id = member["user"]["id"]

    assert client.patch(f"{API}/users/{user_id}", json={}, headers=admin["headers"]).status_code == 422
    assert client.patch(f"{API}/users/{user_id}", json={"role": None}, headers=admin["headers"]).status_code == 422
    assert client.patch(f"{API}/users/{user_id}", json={"is_active": None}, headers=admin["headers"]).status_code == 422
    assert client.patch(f"{API}/users/{user_id}", json={"full_name": " "}, headers=admin["headers"]).status_code == 422
    assert client.patch(f"{API}/users/{user_id}", json={"role": "owner"}, headers=admin["headers"]).status_code == 422
    assert (
        client.patch(f"{API}/users/{uuid.uuid4()}", json={"role": "auditor"}, headers=admin["headers"]).status_code
        == 404
    )


def test_admin_cannot_lock_themselves_out(client: TestClient, register_org) -> None:
    admin = register_org()
    admin_id = admin["user"]["id"]

    demote = client.patch(f"{API}/users/{admin_id}", json={"role": "auditor"}, headers=admin["headers"])
    assert demote.status_code == 409
    assert demote.json()["error"]["code"] == "self_role_change_forbidden"

    patch_deactivate = client.patch(f"{API}/users/{admin_id}", json={"is_active": False}, headers=admin["headers"])
    assert patch_deactivate.status_code == 409
    assert patch_deactivate.json()["error"]["code"] == "self_deactivation_forbidden"

    delete_self = client.delete(f"{API}/users/{admin_id}", headers=admin["headers"])
    assert delete_self.status_code == 409
    assert delete_self.json()["error"]["code"] == "self_deactivation_forbidden"

    me = client.get(f"{API}/auth/me", headers=admin["headers"])
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "admin"


def test_admin_can_remove_another_admin_when_one_remains(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    second_admin = add_user(admin=admin, role="admin")

    demote = client.patch(
        f"{API}/users/{second_admin['user']['id']}",
        json={"role": "auditor"},
        headers=admin["headers"],
    )
    assert demote.status_code == 200
    assert demote.json()["role"] == "auditor"

    # The demoted admin loses admin access at once (auditors may read audit logs, but cannot create users).
    denied = client.post(
        f"{API}/users",
        json={"full_name": "No Longer Admin", "email": unique_email("demoted"), "password": DEFAULT_PASSWORD, "role": "auditor"},
        headers=second_admin["headers"],
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"


def test_delete_user_deactivates_idempotently(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    member = add_user(admin=admin, role="auditor")

    first = client.delete(f"{API}/users/{member['user']['id']}", headers=admin["headers"])
    assert first.status_code == 204
    second = client.delete(f"{API}/users/{member['user']['id']}", headers=admin["headers"])
    assert second.status_code == 204

    fetched = client.get(f"{API}/users/{member['user']['id']}", headers=admin["headers"])
    assert fetched.status_code == 200
    assert fetched.json()["is_active"] is False

    logs = client.get(
        f"{API}/audit-logs",
        params={"action": "user.deactivated"},
        headers=admin["headers"],
    ).json()
    assert logs["total"] == 1
    assert logs["items"][0]["entity_id"] == member["user"]["id"]
