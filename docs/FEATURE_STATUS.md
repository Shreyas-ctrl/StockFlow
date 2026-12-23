# StockFlow — Feature Status

Legend: **Planned** · **In Progress** · **Done** · **Blocked** · **Deferred**

> Last updated: **Phase 9** (all core phases complete; container builds blocked by env).
> A feature is only marked **Done** after its code exists and its tests have actually run.
> Test evidence: backend `pytest` → **79 passed, 0 failed** on PostgreSQL 15.18
> (43 domain/inventory/order tests + 36 API tests), `ruff check app tests` clean;
> frontend `vitest` → **24 passed, 0 failed**, `tsc -b` clean, `npm run build` OK;
> performance measured with real numbers (`docs/PERFORMANCE.md`).

## Backend — Core

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| BE-01 | Project skeleton (config, logging, app factory, health) | Done | `app/main.py` `create_app()`; `test_health_endpoints` |
| BE-02 | Settings from environment (pydantic-settings) + `.env.example` | Done | `app/core/config.py`; validated at startup |
| BE-03 | Database engine/session lifecycle, pooling, graceful shutdown | Done | `app/db/session.py`; `pool_pre_ping` |
| BE-04 | Alembic setup + initial migration | Done | `alembic upgrade head`; autogenerate drift check = no changes |
| BE-05 | Reproducible seed data | Done | `python -m app.seed` (idempotent; 21 balances = 21 movements) |

## Backend — Domain & Data

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| DM-01 | `users`, `roles`, `user_roles` tables + constraints | Done | migration + `lower(email)` unique index |
| DM-02 | `products` (unique SKU, is_active, low-stock threshold) | Done | `test_duplicate_sku_is_rejected_case_insensitively` |
| DM-03 | `warehouses` (unique code) | Done | migration |
| DM-04 | `inventory_balances` (unique product+warehouse, non-negative checks) | Done | `test_check_constraint_*` |
| DM-05 | `inventory_movements` append-only ledger | Done | `test_ledger_totals_match_balance` |
| DM-06 | `orders` + `order_items` | Done | migration + Phase 3 order tests |
| DM-07 | `stock_reservations` | Done | migration + `test_place_reserves_stock_and_records_history` |
| DM-08 | `order_status_history` | Done | migration + history assertions in order tests |
| DM-09 | `audit_events` | Done | written on receipt/adjustment |
| DM-10 | Repository/data-access layer | Done | `catalog`, `inventory`, `audit` repositories |

## Backend — Inventory Correctness

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| INV-01 | Stock receipt increases on-hand + ledger entry (atomic) | Done | `test_receipt_increases_balance_and_writes_ledger` |
| INV-02 | Adjustment (positive/negative) with reason + ledger entry | Done | `test_adjustment_applies_positive_and_negative` |
| INV-03 | Prevent negative on-hand (service + DB check) | Done | `test_adjustment_cannot_go_negative`, `test_check_constraint_blocks_negative_on_hand` |
| INV-04 | Prevent reserving more than available | Done | `test_reserve_insufficient_stock_is_atomic` |
| INV-05 | Reserve / release / fulfill update balance + ledger atomically | Done | `test_reserve_*`, `test_release_*`, `test_fulfill_*` |
| INV-06 | Balance ↔ ledger consistency invariant | Done | `test_ledger_totals_match_balance`; SQL reconciliation = 0 mismatches |
| INV-07 | Concurrent update safety (row locks / conditional update) | Done | `test_two_concurrent_reservations_cannot_oversell`, `test_many_concurrent_reservations_never_exceed_on_hand` |
| INV-08 | Rollback on failed operation leaves no partial writes | Done | `test_multiline_reserve_rolls_back_entirely_on_shortfall` |

## Backend — Orders

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| ORD-01 | Create draft order with validated items | Done | `test_create_draft_order_computes_totals`, `test_create_order_rejects_*` |
| ORD-02 | Order state machine with permitted transitions | Done | `ALLOWED_TRANSITIONS` in `app/services/orders.py`; transition tests |
| ORD-03 | Place order (DRAFT→PLACED) | Done | `test_place_reserves_stock_and_records_history` |
| ORD-04 | Atomic reservation (PLACED→RESERVED) | Done | `test_place_reserves_stock_and_records_history` |
| ORD-05 | Reject invalid/duplicate transitions | Done | `test_place_twice_is_invalid`, `test_fulfill_draft_order_is_invalid`, `test_cancel_after_fulfil_is_invalid` |
| ORD-06 | Cancel with stock release (→CANCELLED) | Done | `test_cancel_reserved_order_releases_stock`, `test_cancel_draft_order` |
| ORD-07 | Fulfillment deducts reserved stock (→FULFILLED) | Done | `test_fulfill_deducts_on_hand_and_closes_reservation` |
| ORD-08 | Prevent double fulfillment | Done | `test_fulfill_twice_is_invalid_and_does_not_double_deduct`, `test_concurrent_fulfilment_happens_only_once` |
| ORD-09 | Idempotent order placement via idempotency key (DB unique) | Done | `test_same_idempotency_key_returns_same_order`, `test_concurrent_duplicate_keys_create_one_order` |
| ORD-10 | Status history + inventory movements recorded per transition | Done | `test_full_lifecycle_keeps_ledger_and_balance_in_sync` |
| ORD-11 | Reservation-failure recovery (order stays PLACED, retry via reserve) | Done | `test_place_with_insufficient_stock_keeps_order_placed`, `test_reserve_retry_succeeds_after_stock_arrives` |

## Backend — API & Security

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| API-01 | Versioned `/api/v1` router | Done | `app/api/v1/router.py`; 24 documented paths |
| API-02 | Consistent error envelope + status codes | Done | `app/api/errors.py`; `error.code` assertions in API tests |
| API-03 | Pagination / filtering / sorting | Done | `test_list_products_pagination_and_search`; `Page` schema |
| API-04 | Auth (login, JWT, current user) | Done | `test_api_auth.py` (login, `/auth/me`, bad creds 401) |
| API-05 | Roles: Administrator, Inventory Manager, Order Operator | Done | `app/dependencies/auth.py` `has_role`/`require_roles` |
| API-06 | Endpoint-level authorization enforced server-side | Done | `test_api_authz.py` (operator 403s, admin access) |
| API-07 | Products / Warehouses / Balances / Movements endpoints | Done | `test_api_catalog.py`, `test_api_inventory.py` |
| API-08 | Inventory receipt / adjustment endpoints | Done | `test_api_inventory.py` (201 receipt, 409 negative) |
| API-09 | Orders endpoints + lifecycle actions | Done | `test_api_orders.py` (create/place/fulfill/cancel) |
| API-10 | Dashboard summary endpoint (real data) | Done | `app/services/dashboard.py`; `GET /dashboard/summary` |
| API-11 | Health + readiness endpoints | Done | `GET /health`, `GET /health/ready` (DB probe) |

## Frontend

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| FE-01 | Vite + React + TS project, API client, auth context | Done | `frontend/`; `src/api/client.ts`, `src/auth/` ; typecheck + build pass |
| FE-02 | Login page | Done | `src/pages/LoginPage.tsx`; auth.test.tsx covers login flow |
| FE-03 | Dashboard (real backend data) | Done | `src/pages/DashboardPage.tsx`; uses `GET /dashboard/summary` |
| FE-04 | Product catalogue | Done | `src/pages/ProductsPage.tsx` (search, pagination, create/edit) |
| FE-05 | Warehouse inventory view | Done | `src/pages/InventoryPage.tsx` + `WarehousesPage.tsx` |
| FE-06 | Stock movement history | Done | `src/pages/MovementsPage.tsx` (filters by product/warehouse/type) |
| FE-07 | Order list with search/filter | Done | `src/pages/OrdersPage.tsx` (status filter, search, pagination) |
| FE-08 | Order details + lifecycle actions | Done | `src/pages/OrderDetailPage.tsx` (place/reserve/fulfil/cancel) |
| FE-09 | User/role management (admin) | Done | `src/pages/UsersPage.tsx` (create user, edit roles/active) |
| FE-10 | Loading / empty / error / validation states | Done | `StateViews.tsx` + TanStack Query states; rendered on every page |

## Testing

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| TS-01 | pytest fixtures + isolated test DB | Done | `tests/conftest.py` (migrated schema + TRUNCATE) |
| TS-02 | Service-layer business-rule tests | Done | `test_inventory_correctness.py`, `test_orders.py` |
| TS-03 | API validation + status-code tests | Done | `test_api_catalog.py`, `test_api_inventory.py`, `test_api_orders.py` (36 API tests) |
| TS-04 | Authn/authz tests | Done | `test_api_auth.py`, `test_api_authz.py` |
| TS-05 | DB constraint tests | Done | `test_duplicate_sku_*`, `test_check_constraint_*` |
| TS-06 | Order state-transition tests | Done | `test_orders.py` (14 tests) |
| TS-07 | Reservation/release + oversell tests | Done | `test_inventory_concurrency.py`, `test_order_concurrency.py` |
| TS-08 | Idempotency / duplicate-request tests | Done | `test_order_idempotency.py` |
| TS-09 | Transaction rollback tests | Done | `test_multiline_reserve_rolls_back_entirely_on_shortfall` |
| TS-10 | Concurrency tests on real PostgreSQL | Done | 6 tests across inventory + order + idempotency, stable across repeated runs |
| TS-11 | Inventory reconciliation tests | Done | `test_ledger_totals_match_balance` + SQL check |

## Infrastructure & Docs

| ID | Feature | Status | Verified by |
|----|---------|--------|-------------|
| IN-01 | Dockerfile (backend) | Blocked (build) | File shipped; build impossible here — Docker Hub CDN EOF (ADR-0016); host steps verified |
| IN-02 | Dockerfile (frontend, Nginx build) | Blocked (build) | File shipped; build impossible here; `npm ci`+`npm run build` verified on host |
| IN-03 | docker-compose: postgres + api (+ web/profile) | Done (db) / Blocked (api+web builds) | `db` running & healthy; `--profile full` validated via `docker compose config` |
| IN-04 | Persistent volume for dev database | Done | `stockflow_pgdata` volume |
| IN-05 | README, setup, troubleshooting | Done | `README.md` (quick start, tests, layout, troubleshooting in OPERATIONS) |
| IN-06 | Structured logs + correlation IDs | Done | `app/api/middleware.py` sets X-Request-ID; request_id in logs + error envelope |
| IN-07 | Migration + backup/restore docs | Done | `docs/OPERATIONS.md` (with verified commands) |
| IN-08 | Clean-setup verification | Partially verified | Host path re-verified end-to-end; container build blocked (ADR-0016) |
| IN-09 | Pinned dependency lock file | Done | `backend/requirements.lock.txt` |

## Deferred / Optional (only with demonstrated need)

| ID | Feature | Status | Reason |
|----|---------|--------|--------|
| OP-01 | Redis caching / background jobs | Deferred | No requirement yet; never source of truth |
| OP-02 | Rate limiting | Deferred | Not justified for internal B2B threat profile; reasoning in `OPERATIONS.md` §7 |
| OP-03 | Cloud deployment | Deferred | Documented only; no public deploy claimed |
