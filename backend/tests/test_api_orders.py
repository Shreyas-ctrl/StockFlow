"""API tests for the order lifecycle endpoints."""

from __future__ import annotations

from decimal import Decimal

from app.models.enums import OrderStatus, RoleName
from app.services.inventory import InventoryService


def _operator(make_user, auth_headers) -> dict[str, str]:
    make_user("op@example.com", roles=(RoleName.ORDER_OPERATOR,))
    return auth_headers("op@example.com")


def _stock(session, product_id: int, warehouse_id: int, quantity: int) -> None:
    InventoryService(session).receive_stock(
        product_id=product_id, warehouse_id=warehouse_id, quantity=quantity
    )
    session.commit()


def test_create_draft_order_computes_total(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product(unit_price=Decimal("10.00"))
    warehouse = make_warehouse()
    session.commit()
    headers = _operator(make_user, auth_headers)

    response = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "customer_name": "Acme Retail",
            "items": [{"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 3}],
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == OrderStatus.DRAFT.value
    assert Decimal(body["total_amount"]) == Decimal("30.00")
    assert body["items"][0]["sku"] == product.sku


def test_idempotent_create_returns_same_order(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    session.commit()
    headers = {**_operator(make_user, auth_headers), "Idempotency-Key": "KEY-1"}
    payload = {
        "customer_name": "Acme",
        "items": [{"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 1}],
    }

    first = client.post("/api/v1/orders", headers=headers, json=payload)
    second = client.post("/api/v1/orders", headers=headers, json=payload)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]


def test_place_and_fulfill_order(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    _stock(session, product.id, warehouse.id, 10)
    headers = _operator(make_user, auth_headers)

    order = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "customer_name": "Acme",
            "items": [{"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 4}],
        },
    ).json()

    placed = client.post(f"/api/v1/orders/{order['id']}/place", headers=headers)
    assert placed.status_code == 200, placed.text
    assert placed.json()["status"] == OrderStatus.RESERVED.value
    assert placed.json()["items"][0]["reservation_status"] == "ACTIVE"

    balance = client.get(
        f"/api/v1/inventory/balances/{product.id}/{warehouse.id}", headers=headers
    ).json()
    assert balance["quantity_reserved"] == 4

    fulfilled = client.post(f"/api/v1/orders/{order['id']}/fulfill", headers=headers)
    assert fulfilled.status_code == 200, fulfilled.text
    assert fulfilled.json()["status"] == OrderStatus.FULFILLED.value

    balance_after = client.get(
        f"/api/v1/inventory/balances/{product.id}/{warehouse.id}", headers=headers
    ).json()
    assert balance_after["quantity_on_hand"] == 6
    assert balance_after["quantity_reserved"] == 0

    again = client.post(f"/api/v1/orders/{order['id']}/fulfill", headers=headers)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "invalid_transition"


def test_place_with_insufficient_stock_leaves_order_placed(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    _stock(session, product.id, warehouse.id, 2)
    headers = _operator(make_user, auth_headers)

    order = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "customer_name": "Acme",
            "items": [{"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 5}],
        },
    ).json()

    response = client.post(f"/api/v1/orders/{order['id']}/place", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "insufficient_stock"

    persisted = client.get(f"/api/v1/orders/{order['id']}", headers=headers).json()
    assert persisted["status"] == OrderStatus.PLACED.value


def test_cancel_reserved_order_releases_stock(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    _stock(session, product.id, warehouse.id, 10)
    headers = _operator(make_user, auth_headers)

    order = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "customer_name": "Acme",
            "items": [{"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 6}],
        },
    ).json()
    client.post(f"/api/v1/orders/{order['id']}/place", headers=headers)

    cancelled = client.post(
        f"/api/v1/orders/{order['id']}/cancel",
        headers=headers,
        json={"reason": "Customer changed their mind"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == OrderStatus.CANCELLED.value

    balance = client.get(
        f"/api/v1/inventory/balances/{product.id}/{warehouse.id}", headers=headers
    ).json()
    assert balance["quantity_reserved"] == 0
    assert balance["quantity_on_hand"] == 10


def test_unknown_order_returns_not_found(client, make_user, auth_headers) -> None:
    headers = _operator(make_user, auth_headers)
    response = client.get("/api/v1/orders/999999", headers=headers)
    assert response.status_code == 404


def test_create_order_with_empty_items_is_rejected(client, make_user, auth_headers) -> None:
    headers = _operator(make_user, auth_headers)
    response = client.post(
        "/api/v1/orders",
        headers=headers,
        json={"customer_name": "Acme", "items": []},
    )
    assert response.status_code == 422
