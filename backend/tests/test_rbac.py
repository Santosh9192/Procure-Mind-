from fastapi.testclient import TestClient

from tests.conftest import API


def test_protected_routes_reject_unauthenticated_requests(client: TestClient) -> None:
    requests = [
        ("GET", f"{API}/auth/me", None),
        ("GET", f"{API}/users", None),
        ("POST", f"{API}/users", {"full_name": "X User", "email": "x@example.com", "password": "Str0ngPassw0rd!", "role": "auditor"}),
        ("GET", f"{API}/organizations/current", None),
        ("PATCH", f"{API}/organizations/current", {"name": "Hijacked"}),
        ("GET", f"{API}/audit-logs", None),
    ]
    for method, path, body in requests:
        response = client.request(method, path, json=body)
        assert response.status_code == 401, (method, path, response.text)
        assert response.json()["error"]["code"] == "not_authenticated"


def test_registration_assigns_admin_role(client: TestClient, register_org) -> None:
    admin = register_org()
    assert admin["user"]["role"] == "admin"


def test_admin_can_manage_users_and_organization(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    member = add_user(admin=admin, role="procurement_manager")

    listed = client.get(f"{API}/users", headers=admin["headers"])
    assert listed.status_code == 200
    assert listed.json()["total"] == 2

    created = client.post(
        f"{API}/users",
        json={
            "full_name": "New Auditor",
            "email": "new.auditor@example.com",
            "password": "Str0ngPassw0rd!",
            "role": "auditor",
        },
        headers=admin["headers"],
    )
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "auditor"

    updated = client.patch(
        f"{API}/organizations/current",
        json={"name": "Acme Global"},
        headers=admin["headers"],
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Acme Global"

    audit = client.get(f"{API}/audit-logs", headers=admin["headers"])
    assert audit.status_code == 200
    actions = {item["action"] for item in audit.json()["items"]}
    assert {"organization.updated", "user.created", "auth.register"} <= actions
    assert all(item["organization_id"] == admin["organization"]["id"] for item in audit.json()["items"])


def test_procurement_manager_permissions(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    manager = add_user(admin=admin, role="procurement_manager")

    # Allowed: read users and organization.
    assert client.get(f"{API}/users", headers=manager["headers"]).status_code == 200
    assert client.get(f"{API}/organizations/current", headers=manager["headers"]).status_code == 200

    # Denied: user management, organization changes, audit logs.
    create = client.post(
        f"{API}/users",
        json={"full_name": "Nope", "email": "nope@example.com", "password": "Str0ngPassw0rd!", "role": "auditor"},
        headers=manager["headers"],
    )
    assert create.status_code == 403
    assert create.json()["error"]["code"] == "permission_denied"

    assert (
        client.patch(f"{API}/organizations/current", json={"name": "Other"}, headers=manager["headers"]).status_code
        == 403
    )
    assert client.patch(f"{API}/users/{admin['user']['id']}", json={"role": "auditor"}, headers=manager["headers"]).status_code == 403
    assert client.delete(f"{API}/users/{admin['user']['id']}", headers=manager["headers"]).status_code == 403
    assert client.get(f"{API}/audit-logs", headers=manager["headers"]).status_code == 403


def test_auditor_is_read_only(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")

    # Allowed: read users, organization and audit logs.
    assert client.get(f"{API}/users", headers=auditor["headers"]).status_code == 200
    assert client.get(f"{API}/users/{admin['user']['id']}", headers=auditor["headers"]).status_code == 200
    assert client.get(f"{API}/organizations/current", headers=auditor["headers"]).status_code == 200
    assert client.get(f"{API}/audit-logs", headers=auditor["headers"]).status_code == 200

    # Denied: every write.
    create = client.post(
        f"{API}/users",
        json={"full_name": "Nope", "email": "nope2@example.com", "password": "Str0ngPassw0rd!", "role": "auditor"},
        headers=auditor["headers"],
    )
    assert create.status_code == 403
    assert client.patch(f"{API}/organizations/current", json={"name": "Other"}, headers=auditor["headers"]).status_code == 403
    assert client.patch(f"{API}/users/{admin['user']['id']}", json={"role": "auditor"}, headers=auditor["headers"]).status_code == 403
    assert client.delete(f"{API}/users/{admin['user']['id']}", headers=auditor["headers"]).status_code == 403
    assert client.patch(f"{API}/users/{auditor['user']['id']}", json={"full_name": "Self Edit"}, headers=auditor["headers"]).status_code == 403


def test_user_cannot_escalate_own_role_via_database_role(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")
    # Even if somebody changed the role in the database, authorization uses the database value.
    # Auditor claims must therefore be ignored: here we assert the auditor is still denied.
    response = client.patch(
        f"{API}/users/{auditor['user']['id']}",
        json={"role": "admin"},
        headers=auditor["headers"],
    )
    assert response.status_code == 403
