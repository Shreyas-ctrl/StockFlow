# StockFlow — API Contract

> Phase 1 design document. **Proposal — pending approval.**
> Base path: `/api/v1`. All bodies are JSON. OpenAPI is served at `/api/v1/openapi.json`
> and Swagger UI at `/docs`.

---

## 1. Conventions

- **Auth:** `Authorization: Bearer <JWT>` on all endpoints except `POST /auth/login` and health.
- **IDs:** integer surrogate keys; orders also expose a human `order_number`.
- **Errors:** uniform envelope (see §2).
- **Pagination:** `?page=1&page_size=20` (1-based). `page_size` capped (default 20, max 100).
  Responses include `items`, `total`, `page`, `page_size`, `pages`.
- **Sorting:** `?sort=created_at&order=desc` (whitelisted fields per resource).
- **Filtering:** resource-specific query params (documented per endpoint).
- **Idempotency:** `Idempotency-Key` header supported on `POST /orders`.
- **Correlation:** every response includes `X-Request-ID`; errors echo it.
- **Timestamps:** ISO-8601 UTC (`2026-10-17T10:15:30Z`).

---

## 2. Error Envelope

```json
{
  "error": {
    "code": "insufficient_stock",
    "message": "Insufficient available stock",
    "details": [
      {"product_id": 3, "warehouse_id": 1, "requested": 5, "available": 2}
    ],
    "request_id": "b0f1c2..."
  }
}
```

| `code` | HTTP | Meaning |
|--------|------|---------|
| `validation_error` | 422 | Schema/field validation failed (`details` lists field errors) |
| `not_found` | 404 | Resource does not exist |
| `conflict` | 409 | Duplicate SKU/order number, or DB uniqueness violation |
| `insufficient_stock` | 409 | Not enough available stock to reserve |
| `invalid_transition` | 409 | Order state transition not allowed |
| `unauthenticated` | 401 | Missing/invalid/expired token, or bad credentials |
| `forbidden` | 403 | Authenticated but role not permitted |
| `service_unavailable` | 503 | DB/dependency unavailable (readiness) |
| `internal_error` | 500 | Unexpected error (details hidden; logged) |

---

## 3. Authentication & Users

| Method | Path | Role | Description |
|--------|------|------|-------------|
| POST | `/auth/login` | public | Exchange credentials for a token |
| GET | `/auth/me` | any | Current user + roles |
| GET | `/users` | Admin | List users (paginated) |
| POST | `/users` | Admin | Create a user |
| PATCH | `/users/{id}` | Admin | Update status / roles |
| GET | `/roles` | Admin | List roles |

**POST /auth/login**
```json
// request
{ "email": "admin@stockflow.dev", "password": "••••••••" }
// 200
{ "access_token": "eyJ...", "token_type": "bearer", "expires_in": 3600,
  "user": { "id": 1, "email": "admin@stockflow.dev", "full_name": "Ada Admin",
            "roles": ["ADMINISTRATOR"], "is_active": true } }
// 401 -> { "error": { "code": "unauthenticated", ... } }
```

**POST /users** (Admin)
```json
{ "email": "im@stockflow.dev", "full_name": "Ivy Manager",
  "password": "min-12-chars", "roles": ["INVENTORY_MANAGER"] }
```

---

## 4. Products

| Method | Path | Role | Description |
|--------|------|------|-------------|
| GET | `/products` | any | List (`page`, `page_size`, `q`, `is_active`, `sort`) |
| POST | `/products` | Admin, Inv Mgr | Create |
| GET | `/products/{id}` | any | Retrieve |
| PATCH | `/products/{id}` | Admin, Inv Mgr | Update (partial) |

```json
// POST /products
{ "sku": "WIDGET-001", "name": "Blue Widget", "description": "…",
  "unit_price": "19.99", "unit_of_measure": "UNIT", "low_stock_threshold": 25 }
// 201 -> product with id, is_active=true, timestamps
// 409 duplicate sku -> { "error": { "code": "conflict", ... } }
```

---

## 5. Warehouses

| Method | Path | Role | Description |
|--------|------|------|-------------|
| GET | `/warehouses` | any | List |
| POST | `/warehouses` | Admin, Inv Mgr | Create |
| GET | `/warehouses/{id}` | any | Retrieve |
| PATCH | `/warehouses/{id}` | Admin, Inv Mgr | Update |

```json
{ "code": "WH-DEL", "name": "Delhi DC", "city": "New Delhi", "country": "IN" }
```

---

## 6. Inventory

| Method | Path | Role | Description |
|--------|------|------|-------------|
| GET | `/inventory/balances` | any | Balances (`product_id`, `warehouse_id`, `low_stock=true`, pagination) |
| GET | `/inventory/balances/{product_id}/{warehouse_id}` | any | Single balance |
| POST | `/inventory/receipts` | Admin, Inv Mgr | Receive stock |
| POST | `/inventory/adjustments` | Admin, Inv Mgr | Adjust stock |
| GET | `/inventory/movements` | any | Ledger (`product_id`, `warehouse_id`, `movement_type`, `from`, `to`, pagination) |
| GET | `/inventory/movements/{id}` | any | Single movement |

**Balance representation**
```json
{ "product_id": 3, "warehouse_id": 1, "quantity_on_hand": 120,
  "quantity_reserved": 30, "quantity_available": 90, "updated_at": "..." }
```
>`quantity_available` is **derived** (`on_hand - reserved`), never stored.

**POST /inventory/receipts**
```json
{ "product_id": 3, "warehouse_id": 1, "quantity": 50, "reason": "PO-4471 receipt" }
// 201 -> { "balance": {...}, "movement": { "id": 91, "movement_type": "RECEIPT", ... } }
```

**POST /inventory/adjustments**
```json
{ "product_id": 3, "warehouse_id": 1, "quantity_delta": -4,
  "reason": "Damaged during handling" }
// 201 success | 409 insufficient_stock (would drive on_hand negative) | 422 invalid
```
> `reason` is **required** for adjustments and must be non-empty.

---

## 7. Orders

| Method | Path | Role | Description |
|--------|------|------|-------------|
| GET | `/orders` | any | List (`status`, `customer`, `from`, `to`, `q`, pagination, sort) |
| POST | `/orders` | Admin, Order Op | Create **draft** (supports idempotency) |
| GET | `/orders/{id}` | any | Retrieve with items + history |
| POST | `/orders/{id}/place` | Admin, Order Op | `DRAFT → PLACED` (attempts reservation) |
| POST | `/orders/{id}/reserve` | Admin, Order Op | `PLACED → RESERVED` (retry reservation) |
| POST | `/orders/{id}/cancel` | Admin, Order Op | `→ CANCELLED` (releases stock) |
| POST | `/orders/{id}/fulfill` | Admin, Order Op, Inv Mgr | `RESERVED → FULFILLED` |

**POST /orders** (create draft)
```json
// header: Idempotency-Key: 8f2c-...
{
  "customer_name": "Acme Retail",
  "customer_email": "buyer@acme.example",
  "notes": "Deliver before Friday",
  "items": [
    { "product_id": 3, "warehouse_id": 1, "quantity": 10 },
    { "product_id": 7, "warehouse_id": 2, "quantity": 5, "unit_price": "12.50" }
  ]
}
// 201 (new) or 200 (idempotent replay) -> order with items, total_amount, status=DRAFT
```
> `unit_price` is optional per line; if omitted the current product price is snapshotted.

**POST /orders/{id}/place** → `200`
```json
{ "id": 12, "order_number": "SO-2026-000012", "status": "RESERVED",
  "placed_at": "...", "reserved_at": "...", "items": [ ... ],
  "reservations": [ {"order_item_id": 31, "quantity": 10, "status": "ACTIVE"} ] }
```
> If reservation fails: `409 insufficient_stock`, order **stays `PLACED`**, a
> `RESERVATION_FAILED` history entry is recorded, and no stock is held.

**POST /orders/{id}/cancel** → `200` order with `status=CANCELLED` and released reservations.
**POST /orders/{id}/fulfill** → `200` order with `status=FULFILLED`; second call → `409 invalid_transition`.

### Order representation
```json
{
  "id": 12, "order_number": "SO-2026-000012", "status": "RESERVED",
  "customer_name": "Acme Retail", "customer_email": "buyer@acme.example",
  "total_amount": "318.75", "created_by": 4,
  "created_at": "...", "placed_at": "...", "reserved_at": "...",
  "items": [
    { "id": 31, "product_id": 3, "sku": "WIDGET-001", "warehouse_id": 1,
      "quantity": 10, "unit_price": "19.99", "line_total": "199.90",
      "reservation_status": "ACTIVE" }
  ],
  "history": [
    { "from_status": null, "to_status": "DRAFT", "changed_by": 4, "created_at": "..." },
    { "from_status": "DRAFT", "to_status": "PLACED", "changed_by": 4, "created_at": "..." },
    { "from_status": "PLACED", "to_status": "RESERVED", "changed_by": 4, "created_at": "..." }
  ]
}
```

---

## 8. Dashboard & Health

| Method | Path | Role | Description |
|--------|------|------|-------------|
| GET | `/dashboard/summary` | any | Aggregated real data |
| GET | `/health` | public | Liveness (no DB) |
| GET | `/health/ready` | public | Readiness (checks DB; 503 if down) |

**GET /dashboard/summary**
```json
{
  "active_products": 18,
  "active_warehouses": 4,
  "pending_orders": 6,
  "low_stock_products": [ { "product_id": 7, "sku": "GADGET-003",
                            "name": "Red Gadget", "available": 4, "threshold": 25 } ],
  "stock_by_warehouse": [ { "warehouse_id": 1, "warehouse": "Delhi DC",
                            "on_hand": 1240, "reserved": 120 } ],
  "recent_movements": [ { "id": 91, "movement_type": "RECEIPT",
                          "product_id": 3, "warehouse_id": 1, "quantity_delta_on_hand": 50,
                          "created_at": "..." } ]
}
```
> All values are computed from the database. No hardcoded figures.

**GET /health** → `200 {"status":"ok"}`
**GET /health/ready** → `200 {"status":"ready","database":"up"}` or `503 {"status":"not_ready","database":"down"}`

---

## 9. Status Codes Summary

| Code | Used for |
|------|----------|
| 200 | Successful read/update/transition, idempotent replay |
| 201 | Resource created |
| 204 | (optional) successful delete/no-body actions |
| 400 | Malformed request (rare; 422 preferred for body) |
| 401 | Missing/invalid credentials |
| 403 | Authenticated but not permitted |
| 404 | Unknown resource |
| 409 | Conflict: duplicate, insufficient stock, invalid transition |
| 422 | Validation failure |
| 500 | Unexpected server error |
| 503 | Dependency unavailable |

---

## 10. Authorization Matrix (server-enforced)

| Endpoint group | Admin | Inv Mgr | Order Op |
|----------------|:-----:|:-------:|:--------:|
| `/auth/*` | ✅ | ✅ | ✅ |
| `/users`, `/roles` | ✅ | ❌ | ❌ |
| `POST/PATCH /products`, `/warehouses` | ✅ | ✅ | ❌ |
| `GET /products`, `/warehouses` | ✅ | ✅ | ✅ |
| `POST /inventory/receipts`, `/adjustments` | ✅ | ✅ | ❌ |
| `GET /inventory/*` | ✅ | ✅ | ✅ |
| `POST /orders`, `/place`, `/reserve`, `/cancel` | ✅ | ❌ | ✅ |
| `POST /orders/{id}/fulfill` | ✅ | ✅ | ✅ |
| `GET /orders*`, `/dashboard/*` | ✅ | ✅ | ✅ |

Unauthorized → `403 forbidden`; unauthenticated → `401 unauthenticated`.

---

## 11. Example End-to-End Flow

```
POST /auth/login                       -> token (Order Operator)
POST /orders            (Idem-Key: K1) -> 201 DRAFT order
POST /orders/12/place                  -> 200 RESERVED + reservations ACTIVE
GET  /inventory/balances?product_id=3  -> reserved increased
POST /orders/12/fulfill                -> 200 FULFILLED, on_hand & reserved decreased
GET  /inventory/movements?reference_id=12 -> RESERVATION + FULFILLMENT ledger rows
POST /orders/12/fulfill                -> 409 invalid_transition
```
