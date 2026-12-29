"""Integration tests for purchase orders, line items and totals."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from tests.conftest import API


def test_create_purchase_order_computes_totals_with_decimals(
    client: TestClient, register_org, create_vendor
) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    response = client.post(
        f"{API}/purchase-orders",
        json={
            "po_number": " PO-2026-1001 ",
            "vendor_id": vendor["id"],
            "issue_date": "2026-03-01",
            "expected_delivery_date": "2026-03-20",
            "currency": "usd",
            "tax_amount": "50.00",
            "notes": "Urgent order",
            "items": [
                {"description": "Industrial Bearings", "quantity": "10", "unit_price": "25.00"},
                {"description": "Steel Fasteners Kit", "quantity": "20", "unit_price": "12.50"},
            ],
        },
        headers=admin["headers"],
    )
    assert response.status_code == 201, response.text
    po = response.json()
    assert po["po_number"] == "PO-2026-1001"
    assert po["status"] == "draft"
    assert po["currency"] == "USD"
    assert po["vendor"]["id"] == vendor["id"]
    assert [item["line_number"] for item in po["items"]] == [1, 2]
    assert po["items"][0]["line_total"] == "250.00"
    assert po["items"][1]["line_total"] == "250.00"
    assert po["subtotal"] == "500.00"
    assert po["tax_amount"] == "50.00"
    assert po["total_amount"] == "550.00"

    # Decimal rounding is deterministic: 3 x 0.335 = 1.01 (ROUND_HALF_UP).
    rounding = client.post(
        f"{API}/purchase-orders",
        json={
            "po_number": "PO-ROUND",
            "vendor_id": vendor["id"],
            "issue_date": "2026-03-01",
            "items": [{"description": "Rounding item", "quantity": "3", "unit_price": "0.335"}],
        },
        headers=admin["headers"],
    )
    assert rounding.status_code == 201, rounding.text
    assert rounding.json()["items"][0]["line_total"] == "1.01"
    assert rounding.json()["total_amount"] == "1.01"

    logs = client.get(f"{API}/audit-logs", params={"action": "purchase_order.created"}, headers=admin["headers"]).json()
    assert logs["total"] == 2
    assert {item["metadata"]["po_number"] for item in logs["items"]} == {"PO-ROUND", "PO-2026-1001"}


def test_purchase_order_duplicate_number_and_unknown_vendor(client: TestClient, register_org, create_vendor) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    payload = {
        "po_number": "PO-2026-1001",
        "vendor_id": vendor["id"],
        "issue_date": "2026-03-01",
        "items": [{"description": "Industrial Bearings", "quantity": "10", "unit_price": "25.00"}],
    }
    assert client.post(f"{API}/purchase-orders", json=payload, headers=admin["headers"]).status_code == 201
    duplicate = client.post(f"{API}/purchase-orders", json={**payload, "po_number": "po-2026-1001"}, headers=admin["headers"])
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "po_number_exists"

    unknown_vendor = client.post(
        f"{API}/purchase-orders", json={**payload, "po_number": "PO-X", "vendor_id": str(uuid.uuid4())}, headers=admin["headers"]
    )
    assert unknown_vendor.status_code == 404
    assert unknown_vendor.json()["error"]["code"] == "vendor_not_found"


def test_purchase_order_validation_errors(client: TestClient, register_org, create_vendor) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    base = {
        "po_number": "PO-VALID",
        "vendor_id": vendor["id"],
        "issue_date": "2026-03-01",
        "items": [{"description": "Item A", "quantity": "1", "unit_price": "10.00"}],
    }
    cases = [
        {"items": []},
        {"po_number": " "},
        {"issue_date": "not-a-date"},
        {"tax_amount": "-1.00"},
        {"currency": "US"},
        {"items": [{"description": "Bad qty", "quantity": "0", "unit_price": "10.00"}]},
        {"items": [{"description": "Bad price", "quantity": "1", "unit_price": "-5.00"}]},
    ]
    for override in cases:
        response = client.post(f"{API}/purchase-orders", json={**base, **override}, headers=admin["headers"])
        assert response.status_code == 422, (override, response.text)

    bad_dates = client.post(
        f"{API}/purchase-orders",
        json={**base, "expected_delivery_date": "2026-02-01"},
        headers=admin["headers"],
    )
    assert bad_dates.status_code == 422, bad_dates.text
    assert bad_dates.json()["error"]["code"] == "invalid_dates"


def test_list_search_filter_and_pagination(client: TestClient, register_org, create_vendor, create_po) -> None:
    admin = register_org()
    vendor_a = create_vendor(admin, name="Acme Industrial Supplies Inc.", code="V-001")
    vendor_b = create_vendor(admin, name="Zeta Trading LLC", code="V-002", tax_id="US-11-2222222")
    create_po(admin, vendor_a["id"], po_number="PO-2026-1001")
    create_po(admin, vendor_a["id"], po_number="PO-2026-1002")
    create_po(admin, vendor_b["id"], po_number="PO-2026-2001")

    all_pos = client.get(f"{API}/purchase-orders", headers=admin["headers"]).json()
    assert all_pos["total"] == 3
    assert client.get(f"{API}/purchase-orders", params={"search": "2001"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/purchase-orders", params={"search": "zeta"}, headers=admin["headers"]).json()["total"] == 1
    assert client.get(f"{API}/purchase-orders", params={"vendor_id": vendor_a["id"]}, headers=admin["headers"]).json()["total"] == 2
    assert client.get(f"{API}/purchase-orders", params={"status": "issued"}, headers=admin["headers"]).json()["total"] == 0
    page = client.get(f"{API}/purchase-orders", params={"limit": 1, "offset": 1}, headers=admin["headers"]).json()
    assert page["total"] == 3 and len(page["items"]) == 1 and page["limit"] == 1


def test_update_header_and_status_transitions(client: TestClient, register_org, create_vendor, create_po) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    po = create_po(admin, vendor["id"])
    po_id = po["id"]

    # Draft: tax and notes can change, totals are recomputed.
    updated = client.patch(
        f"{API}/purchase-orders/{po_id}",
        json={"tax_amount": "75.50", "notes": "Updated note", "expected_delivery_date": "2026-04-01"},
        headers=admin["headers"],
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["tax_amount"] == "75.50"
    assert updated.json()["total_amount"] == "575.50"
    assert updated.json()["notes"] == "Updated note"

    # Draft -> issued.
    issued = client.patch(f"{API}/purchase-orders/{po_id}", json={"status": "issued"}, headers=admin["headers"])
    assert issued.status_code == 200
    assert issued.json()["status"] == "issued"

    # Not editable after issue.
    blocked = client.patch(f"{API}/purchase-orders/{po_id}", json={"tax_amount": "10.00"}, headers=admin["headers"])
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "po_not_editable"
    blocked_item = client.post(
        f"{API}/purchase-orders/{po_id}/items",
        json={"description": "Late item", "quantity": "1", "unit_price": "1.00"},
        headers=admin["headers"],
    )
    assert blocked_item.status_code == 409
    blocked_delete = client.delete(f"{API}/purchase-orders/{po_id}/items/{po['items'][0]['id']}", headers=admin["headers"])
    assert blocked_delete.status_code == 409

    # Invalid transitions.
    invalid = client.patch(f"{API}/purchase-orders/{po_id}", json={"status": "draft"}, headers=admin["headers"])
    assert invalid.status_code == 409
    assert invalid.json()["error"]["code"] == "invalid_status_transition"
    closed = client.patch(f"{API}/purchase-orders/{po_id}", json={"status": "closed"}, headers=admin["headers"])
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    assert client.patch(f"{API}/purchase-orders/{po_id}", json={"status": "received"}, headers=admin["headers"]).status_code == 409

    # Empty body is rejected.
    assert client.patch(f"{API}/purchase-orders/{po_id}", json={}, headers=admin["headers"]).status_code == 422

    logs = client.get(f"{API}/audit-logs", params={"action": "purchase_order.updated"}, headers=admin["headers"]).json()
    assert logs["total"] >= 3
    assert any(item["metadata"]["changes"].get("status", {}).get("to") == "issued" for item in logs["items"])


def test_item_add_update_delete_recompute_totals(client: TestClient, register_org, create_vendor, create_po) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    po = create_po(admin, vendor["id"])
    po_id = po["id"]

    added = client.post(
        f"{API}/purchase-orders/{po_id}/items",
        json={"description": "Hydraulic Pump Service", "quantity": "2", "unit_price": "75.00"},
        headers=admin["headers"],
    )
    assert added.status_code == 201, added.text
    body = added.json()
    assert len(body["items"]) == 3
    assert body["items"][2]["line_number"] == 3
    assert body["items"][2]["line_total"] == "150.00"
    assert body["subtotal"] == "650.00"
    assert body["total_amount"] == "700.00"
    third_id = body["items"][2]["id"]

    patched = client.patch(
        f"{API}/purchase-orders/{po_id}/items/{third_id}",
        json={"quantity": "3"},
        headers=admin["headers"],
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["items"][2]["line_total"] == "225.00"
    assert patched.json()["subtotal"] == "725.00"
    assert patched.json()["total_amount"] == "775.00"

    removed = client.delete(f"{API}/purchase-orders/{po_id}/items/{third_id}", headers=admin["headers"])
    assert removed.status_code == 204
    after_delete = client.get(f"{API}/purchase-orders/{po_id}", headers=admin["headers"]).json()
    assert len(after_delete["items"]) == 2
    assert after_delete["subtotal"] == "500.00"
    assert after_delete["total_amount"] == "550.00"

    # Unknown item is a 404.
    assert client.patch(f"{API}/purchase-orders/{po_id}/items/{uuid.uuid4()}", json={"quantity": "1"}, headers=admin["headers"]).status_code == 404
    # Invalid item update.
    assert client.patch(f"{API}/purchase-orders/{po_id}/items/{after_delete['items'][0]['id']}", json={}, headers=admin["headers"]).status_code == 422


def test_purchase_order_needs_items_before_issue(client: TestClient, register_org, create_vendor, create_po) -> None:
    admin = register_org()
    vendor = create_vendor(admin)
    po = create_po(admin, vendor["id"])
    po_id = po["id"]
    for item in po["items"]:
        assert client.delete(f"{API}/purchase-orders/{po_id}/items/{item['id']}", headers=admin["headers"]).status_code == 204
    empty = client.get(f"{API}/purchase-orders/{po_id}", headers=admin["headers"]).json()
    assert empty["items"] == [] and empty["total_amount"] == "50.00"  # only the tax remains

    issue = client.patch(f"{API}/purchase-orders/{po_id}", json={"status": "issued"}, headers=admin["headers"])
    assert issue.status_code == 409
    assert issue.json()["error"]["code"] == "po_items_required"


def test_purchase_order_isolation_and_permissions(
    client: TestClient, register_org, add_user, create_vendor, create_po
) -> None:
    admin_a = register_org(organization_name="Alpha LLC")
    admin_b = register_org(organization_name="Beta LLC")
    auditor = add_user(admin=admin_a, role="auditor")
    manager = add_user(admin=admin_a, role="procurement_manager")
    vendor_a = create_vendor(admin_a)
    po = create_po(admin_a, vendor_a["id"])

    assert client.get(f"{API}/purchase-orders/{po['id']}", headers=admin_b["headers"]).status_code == 404
    assert client.patch(f"{API}/purchase-orders/{po['id']}", json={"notes": "hijack"}, headers=admin_b["headers"]).status_code == 404
    assert client.get(f"{API}/purchase-orders", headers=admin_b["headers"]).json()["total"] == 0
    # Vendor from another organization cannot be used.
    cross = client.post(
        f"{API}/purchase-orders",
        json={
            "po_number": "PO-CROSS",
            "vendor_id": vendor_a["id"],
            "issue_date": "2026-03-01",
            "items": [{"description": "Item", "quantity": "1", "unit_price": "1.00"}],
        },
        headers=admin_b["headers"],
    )
    assert cross.status_code == 404

    assert client.get(f"{API}/purchase-orders/{po['id']}", headers=auditor["headers"]).status_code == 200
    assert client.patch(f"{API}/purchase-orders/{po['id']}", json={"notes": "auditor"}, headers=auditor["headers"]).status_code == 403
    assert (
        client.post(
            f"{API}/purchase-orders/{po['id']}/items",
            json={"description": "Auditor item", "quantity": "1", "unit_price": "1.00"},
            headers=auditor["headers"],
        ).status_code
        == 403
    )
    assert client.patch(f"{API}/purchase-orders/{po['id']}", json={"notes": "manager"}, headers=manager["headers"]).status_code == 200
