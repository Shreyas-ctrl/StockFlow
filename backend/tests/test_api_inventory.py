"""API tests for inventory endpoints."""

from __future__ import annotations

from app.models.enums import RoleName


def _manager(make_user, auth_headers) -> dict[str, str]:
    make_user("mgr@example.com", roles=(RoleName.INVENTORY_MANAGER,))
    return auth_headers("mgr@example.com")


def test_receipt_updates_balance_and_ledger(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    session.commit()
    headers = _manager(make_user, auth_headers)

    response = client.post(
        "/api/v1/inventory/receipts",
        headers=headers,
        json={
            "product_id": product.id,
            "warehouse_id": warehouse.id,
            "quantity": 50,
            "reason": "PO-1",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["balance"]["quantity_on_hand"] == 50
    assert body["balance"]["quantity_available"] == 50
    assert body["movement"]["movement_type"] == "RECEIPT"
    assert body["movement"]["quantity_delta_on_hand"] == 50

    balances = client.get(
        f"/api/v1/inventory/balances?product_id={product.id}", headers=headers
    ).json()
    assert balances["total"] == 1

    movements = client.get(
        f"/api/v1/inventory/movements?product_id={product.id}", headers=headers
    ).json()
    assert movements["total"] == 1


def test_receipt_non_positive_quantity_is_rejected(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    session.commit()
    headers = _manager(make_user, auth_headers)

    response = client.post(
        "/api/v1/inventory/receipts",
        headers=headers,
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 0},
    )
    assert response.status_code == 422


def test_adjustment_below_zero_is_insufficient_stock(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    session.commit()
    headers = _manager(make_user, auth_headers)

    client.post(
        "/api/v1/inventory/receipts",
        headers=headers,
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 3},
    )
    response = client.post(
        "/api/v1/inventory/adjustments",
        headers=headers,
        json={
            "product_id": product.id,
            "warehouse_id": warehouse.id,
            "quantity_delta": -10,
            "reason": "Stocktake correction",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "insufficient_stock"


def test_adjustment_requires_reason(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    session.commit()
    headers = _manager(make_user, auth_headers)

    response = client.post(
        "/api/v1/inventory/adjustments",
        headers=headers,
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity_delta": 1},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_unknown_balance_returns_not_found(client, make_user, auth_headers) -> None:
    headers = _manager(make_user, auth_headers)
    response = client.get("/api/v1/inventory/balances/123/456", headers=headers)
    assert response.status_code == 404


def test_low_stock_filter(
    client, session, make_user, auth_headers, make_product, make_warehouse
) -> None:
    product = make_product(low_stock_threshold=10)
    warehouse = make_warehouse()
    session.commit()
    headers = _manager(make_user, auth_headers)

    client.post(
        "/api/v1/inventory/receipts",
        headers=headers,
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 5},
    )
    low = client.get("/api/v1/inventory/balances?low_stock=true", headers=headers).json()
    assert low["total"] == 1

    client.post(
        "/api/v1/inventory/receipts",
        headers=headers,
        json={"product_id": product.id, "warehouse_id": warehouse.id, "quantity": 100},
    )
    low_after = client.get("/api/v1/inventory/balances?low_stock=true", headers=headers).json()
    assert low_after["total"] == 0
