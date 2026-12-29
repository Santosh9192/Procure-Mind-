import uuid

from fastapi.testclient import TestClient

from app.core.security import create_access_token
from tests.conftest import API, DEFAULT_PASSWORD, unique_email


def test_users_are_listed_only_within_own_organization(client: TestClient, register_org, add_user) -> None:
    org_a = register_org(organization_name="Alpha LLC")
    org_b = register_org(organization_name="Beta LLC")
    member_a = add_user(admin=org_a, role="auditor")
    member_b = add_user(admin=org_b, role="auditor")

    list_a = client.get(f"{API}/users", headers=org_a["headers"]).json()
    list_b = client.get(f"{API}/users", headers=org_b["headers"]).json()

    ids_a = {item["id"] for item in list_a["items"]}
    ids_b = {item["id"] for item in list_b["items"]}
    assert ids_a == {org_a["user"]["id"], member_a["user"]["id"]}
    assert ids_b == {org_b["user"]["id"], member_b["user"]["id"]}
    assert ids_a.isdisjoint(ids_b)
    assert list_a["total"] == 2 and list_b["total"] == 2


def test_cross_organization_user_access_returns_404(client: TestClient, register_org) -> None:
    org_a = register_org(organization_name="Alpha LLC")
    org_b = register_org(organization_name="Beta LLC")
    victim = org_b["user"]

    assert client.get(f"{API}/users/{victim['id']}", headers=org_a["headers"]).status_code == 404
    patch = client.patch(
        f"{API}/users/{victim['id']}", json={"role": "auditor", "is_active": False}, headers=org_a["headers"]
    )
    assert patch.status_code == 404
    assert patch.json()["error"]["code"] == "user_not_found"
    assert client.delete(f"{API}/users/{victim['id']}", headers=org_a["headers"]).status_code == 404

    # The victim account is untouched.
    me = client.get(f"{API}/auth/me", headers=org_b["headers"])
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "admin"
    assert me.json()["user"]["is_active"] is True


def test_organization_update_is_scoped(client: TestClient, register_org) -> None:
    org_a = register_org(organization_name="Alpha LLC")
    org_b = register_org(organization_name="Beta LLC")

    updated = client.patch(
        f"{API}/organizations/current", json={"name": "Alpha Renamed"}, headers=org_a["headers"]
    )
    assert updated.status_code == 200
    assert updated.json()["id"] == org_a["organization"]["id"]
    assert updated.json()["name"] == "Alpha Renamed"

    other = client.get(f"{API}/organizations/current", headers=org_b["headers"])
    assert other.json()["name"] == "Beta LLC"
    assert other.json()["id"] == org_b["organization"]["id"]


def test_audit_logs_are_scoped_to_organization(client: TestClient, register_org) -> None:
    org_a = register_org(organization_name="Alpha LLC")
    org_b = register_org(organization_name="Beta LLC")
    admin_b_email = org_b["user"]["email"]

    logs_a = client.get(f"{API}/audit-logs", headers=org_a["headers"]).json()
    logs_b = client.get(f"{API}/audit-logs", headers=org_b["headers"]).json()

    assert logs_a["total"] == 1
    assert logs_a["items"][0]["action"] == "auth.register"
    assert logs_a["items"][0]["entity_id"] == org_a["user"]["id"]
    assert admin_b_email not in str(logs_a)
    assert logs_b["total"] == 1
    assert all(item["organization_id"] == org_b["organization"]["id"] for item in logs_b["items"])


def test_token_with_foreign_organization_claim_is_rejected(client: TestClient, register_org) -> None:
    org_a = register_org(organization_name="Alpha LLC")
    org_b = register_org(organization_name="Beta LLC")

    forged_token, _ = create_access_token(
        user_id=uuid.UUID(org_a["user"]["id"]),
        organization_id=uuid.UUID(org_b["organization"]["id"]),
        role="admin",
    )
    response = client.get(f"{API}/users", headers={"Authorization": f"Bearer {forged_token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


def test_role_claim_in_token_is_not_trusted(client: TestClient, register_org, add_user) -> None:
    admin = register_org()
    auditor = add_user(admin=admin, role="auditor")

    # A token that claims "admin" but belongs to an auditor must still be denied.
    elevated_token, _ = create_access_token(
        user_id=uuid.UUID(auditor["user"]["id"]),
        organization_id=uuid.UUID(admin["organization"]["id"]),
        role="admin",
    )
    response = client.post(
        f"{API}/users",
        json={"full_name": "Escalation", "email": unique_email("esc"), "password": DEFAULT_PASSWORD, "role": "admin"},
        headers={"Authorization": f"Bearer {elevated_token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
