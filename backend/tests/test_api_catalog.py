"""API tests for the product and warehouse catalogue."""

from __future__ import annotations

from app.models.enums import RoleName


def _manager(make_user, auth_headers, client) -> dict[str, str]:
    make_user("mgr@example.com", roles=(RoleName.INVENTORY_MANAGER,))
    return auth_headers("mgr@example.com")


def test_create_and_get_product(client, make_user, auth_headers) -> None:
    headers = _manager(make_user, auth_headers, client)

    created = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "sku": "WIDGET-100",
            "name": "Blue Widget",
            "description": "A widget",
            "unit_price": "19.99",
            "low_stock_threshold": 5,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["sku"] == "WIDGET-100"
    assert body["is_active"] is True

    fetched = client.get(f"/api/v1/products/{body['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]


def test_duplicate_sku_is_a_conflict_case_insensitively(client, make_user, auth_headers) -> None:
    headers = _manager(make_user, auth_headers, client)
    payload = {"sku": "SKU-200", "name": "Widget", "unit_price": "5.00"}

    first = client.post("/api/v1/products", headers=headers, json=payload)
    assert first.status_code == 201

    duplicate = client.post(
        "/api/v1/products", headers=headers, json={**payload, "sku": "sku-200"}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"


def test_unknown_product_returns_not_found_envelope(client, make_user, auth_headers) -> None:
    headers = _manager(make_user, auth_headers, client)
    response = client.get("/api/v1/products/999999", headers=headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_update_product_partial(client, make_user, auth_headers) -> None:
    headers = _manager(make_user, auth_headers, client)
    created = client.post(
        "/api/v1/products",
        headers=headers,
        json={"sku": "SKU-300", "name": "Old Name", "unit_price": "10.00"},
    ).json()

    patched = client.patch(
        f"/api/v1/products/{created['id']}",
        headers=headers,
        json={"name": "New Name", "unit_price": "12.50"},
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["name"] == "New Name"
    assert body["sku"] == "SKU-300"


def test_list_products_pagination_and_search(client, make_user, auth_headers) -> None:
    headers = _manager(make_user, auth_headers, client)
    for index in range(3):
        client.post(
            "/api/v1/products",
            headers=headers,
            json={"sku": f"P-{index}", "name": f"Product {index}", "unit_price": "1.00"},
        )

    page = client.get("/api/v1/products?page=1&page_size=2", headers=headers)
    assert page.status_code == 200
    body = page.json()
    assert body["page_size"] == 2
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["pages"] == 2

    search = client.get("/api/v1/products?q=Product 2", headers=headers).json()
    assert search["total"] == 1
    assert search["items"][0]["name"] == "Product 2"


def test_create_and_list_warehouse(client, make_user, auth_headers) -> None:
    headers = _manager(make_user, auth_headers, client)
    created = client.post(
        "/api/v1/warehouses",
        headers=headers,
        json={"code": "wh-del", "name": "Delhi DC", "city": "New Delhi", "country": "IN"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["code"] == "WH-DEL"

    duplicate = client.post(
        "/api/v1/warehouses", headers=headers, json={"code": "WH-DEL", "name": "Dup"}
    )
    assert duplicate.status_code == 409

    listing = client.get("/api/v1/warehouses", headers=headers).json()
    assert listing["total"] == 1


def test_create_product_invalid_price_returns_validation_error(
    client, make_user, auth_headers
) -> None:
    headers = _manager(make_user, auth_headers, client)
    response = client.post(
        "/api/v1/products",
        headers=headers,
        json={"sku": "SKU-BAD", "name": "Bad", "unit_price": "-1.00"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
