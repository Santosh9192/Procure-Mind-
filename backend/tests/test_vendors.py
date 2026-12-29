"""Integration tests for vendor management and profile change history."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from tests.conftest import API


def test_vendor_crud_and_masked_bank_account(client: TestClient, register_org) -> None:
    admin = register_org()
    created = client.post(
        f"{API}/vendors",
        json={
            "name": "  Acme Industrial Supplies Inc. ",
            "code": "V-001",
            "tax_id": " us-94-1234567 ",
            "contact_email": "AP@Acme.example.com",
            "country": "us",
            "bank_name": "First National Bank",
            "bank_account": "123456789012",
            "status": "active",
        },
        headers=admin["headers"],
    )
    assert created.status_code == 201, created.text
    vendor = created.json()
    assert vendor["name"] == "Acme Industrial Supplies Inc."
    assert vendor["code"] == "V-001"
    assert vendor["tax_id"] == "us-94-1234567"
    assert vendor["country"] == "US"
    assert vendor["status"] == "active"
    assert vendor["bank_account"] == "****9012"  # masked, never returned in full
    vendor_id = vendor["id"]

    fetched = client.get(f"{API}/vendors/{vendor_id}", headers=admin["headers"]).json()
    assert fetched["id"] == vendor_id
    listed = client.get(f"{API}/vendors", params={"search": "acme"}, headers=admin["headers"]).json()
    assert listed["total"] == 1 and listed["items"][0]["id"] == vendor_id
    assert client.get(f"{API}/vendors", params={"status": "blocked"}, headers=admin["headers"]).json()["total"] == 0


def test_duplicate_vendor_code_conflict(client: TestClient, register_org, create_vendor) -> None:
    admin = register_org()
    create_vendor(admin, code="V-100")
    response = client.post(
        f"{API}/vendors",
        json={"name": "Other Vendor", "code": "V-100"},
        headers=admin["headers"],
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "vendor_code_exists"


def test_same_vendor_code_allowed_in_other_organization(client: TestClient, register_org, create_vendor) -> None:
    admin_a = register_org(organization_name="Alpha LLC")
    admin_b = register_org(organization_name="Beta LLC")
    create_vendor(admin_a, code="V-100")
    create_vendor(admin_b, code="V-100")
    assert client.get(f"{API}/vendors", headers=admin_a["headers"]).json()["total"] == 1
    assert client.get(f"{API}/vendors", headers=admin_b["headers"]).json()["total"] == 1


def test_vendor_update_records_profile_change_history(client: TestClient, register_org) -> None:
    admin = register_org()
    vendor = client.post(
        f"{API}/vendors",
        json={"name": "Acme Industrial Supplies Inc.", "code": "V-001", "tax_id": "US-94-1234567", "bank_account": "111122223333"},
        headers=admin["headers"],
    ).json()

    updated = client.patch(
        f"{API}/vendors/{vendor['id']}",
        json={"bank_account": "999988887777", "phone": "+1-555-0100"},
        headers=admin["headers"],
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["bank_account"] == "****7777"
    assert updated.json()["phone"] == "+1-555-0100"

    changes = client.get(f"{API}/vendors/{vendor['id']}/changes", headers=admin["headers"]).json()
    assert changes["total"] == 2
    by_field = {item["field_name"]: item for item in changes["items"]}
    assert by_field["bank_account"]["old_value"] == "****3333"
    assert by_field["bank_account"]["new_value"] == "****7777"
    assert by_field["bank_account"]["changed_by_user_id"] == admin["user"]["id"]
    assert by_field["phone"]["new_value"] == "+1-555-0100"

    # Updating with the same values creates no new history.
    again = client.patch(f"{API}/vendors/{vendor['id']}", json={"phone": "+1-555-0100"}, headers=admin["headers"])
    assert again.status_code == 200
    assert client.get(f"{API}/vendors/{vendor['id']}/changes", headers=admin["headers"]).json()["total"] == 2

    logs = client.get(f"{API}/audit-logs", params={"action": "vendor.updated"}, headers=admin["headers"]).json()
    assert logs["total"] == 1
    assert "bank_account" in logs["items"][0]["metadata"]["changes"]


def test_vendor_tax_id_normalization_changes_history(client: TestClient, register_org) -> None:
    admin = register_org()
    vendor = client.post(
        f"{API}/vendors",
        json={"name": "Tax Vendor", "code": "V-010", "tax_id": "US-94-1234567"},
        headers=admin["headers"],
    ).json()
    updated = client.patch(
        f"{API}/vendors/{vendor['id']}",
        json={"tax_id": "US-00-7654321"},
        headers=admin["headers"],
    )
    assert updated.status_code == 200
    changes = client.get(f"{API}/vendors/{vendor['id']}/changes", headers=admin["headers"]).json()
    assert changes["total"] == 1
    assert changes["items"][0]["field_name"] == "tax_id"


def test_vendor_validation_errors(client: TestClient, register_org) -> None:
    admin = register_org()
    for payload in (
        {"name": "A", "code": "V-1"},
        {"name": "Valid Vendor", "code": ""},
        {"name": "Valid Vendor", "code": "V-2", "country": "USA"},
        {"name": "Valid Vendor", "code": "V-3", "status": "unknown"},
        {"name": "Valid Vendor", "code": "V-4", "contact_email": "not-an-email"},
    ):
        response = client.post(f"{API}/vendors", json=payload, headers=admin["headers"])
        assert response.status_code == 422, (payload, response.text)
    assert client.patch(f"{API}/vendors/{uuid.uuid4()}", json={"name": "Nope"}, headers=admin["headers"]).status_code == 404


def test_vendor_isolation_and_permissions(client: TestClient, register_org, add_user, create_vendor) -> None:
    admin_a = register_org(organization_name="Alpha LLC")
    admin_b = register_org(organization_name="Beta LLC")
    auditor = add_user(admin=admin_a, role="auditor")
    manager = add_user(admin=admin_a, role="procurement_manager")
    vendor = create_vendor(admin_a)

    assert client.get(f"{API}/vendors/{vendor['id']}", headers=admin_b["headers"]).status_code == 404
    assert client.patch(f"{API}/vendors/{vendor['id']}", json={"name": "Hijack"}, headers=admin_b["headers"]).status_code == 404
    assert client.get(f"{API}/vendors/{vendor['id']}/changes", headers=admin_b["headers"]).status_code == 404
    assert client.get(f"{API}/vendors", headers=admin_b["headers"]).json()["total"] == 0
    assert client.get(f"{API}/vendors", headers=auditor["headers"]).json()["total"] == 1

    denied = client.post(f"{API}/vendors", json={"name": "Auditor Vendor", "code": "V-900"}, headers=auditor["headers"])
    assert denied.status_code == 403
    created = client.post(f"{API}/vendors", json={"name": "Manager Vendor", "code": "V-901"}, headers=manager["headers"])
    assert created.status_code == 201
