"""API tests for authorization (RBAC) enforcement."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.enums import RoleName


def test_unauthenticated_request_is_rejected(client: TestClient) -> None:
    response = client.get("/api/v1/products")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_operator_cannot_create_product(client: TestClient, make_user, auth_headers) -> None:
    make_user("op@example.com", roles=(RoleName.ORDER_OPERATOR,))
    headers = auth_headers("op@example.com")

    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"sku": "SKU-1", "name": "Widget", "unit_price": "9.99"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_manager_cannot_create_order(client: TestClient, make_user, auth_headers) -> None:
    make_user("mgr@example.com", roles=(RoleName.INVENTORY_MANAGER,))
    headers = auth_headers("mgr@example.com")

    response = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "customer_name": "Acme",
            "items": [{"product_id": 1, "warehouse_id": 1, "quantity": 1}],
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_manager_can_receive_stock_inventory_allowed(
    client: TestClient, make_user, auth_headers, make_product, make_warehouse, session
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    session.commit()
    make_user("mgr2@example.com", roles=(RoleName.INVENTORY_MANAGER,))
    headers = auth_headers("mgr2@example.com")

    response = client.post(
        "/api/v1/inventory/receipts",
        headers=headers,
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 5},
    )

    assert response.status_code == 201, response.text


def test_only_admin_can_list_users(client: TestClient, make_user, auth_headers) -> None:
    make_user("admin@example.com", roles=(RoleName.ADMINISTRATOR,))
    make_user("op2@example.com", roles=(RoleName.ORDER_OPERATOR,))

    admin_response = client.get("/api/v1/users", headers=auth_headers("admin@example.com"))
    assert admin_response.status_code == 200
    assert admin_response.json()["total"] >= 2

    operator_response = client.get("/api/v1/users", headers=auth_headers("op2@example.com"))
    assert operator_response.status_code == 403


def test_administrator_is_permitted_everywhere(
    client: TestClient, make_user, auth_headers
) -> None:
    make_user("superadmin@example.com", roles=(RoleName.ADMINISTRATOR,))
    headers = auth_headers("superadmin@example.com")

    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"sku": "SKU-ADMIN", "name": "Admin Widget", "unit_price": "1.00"},
    )

    assert response.status_code == 201, response.text
