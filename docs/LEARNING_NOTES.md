# StockFlow — Learning Notes

Interview-oriented notes tied to the **actual code**. Written incrementally; this entry
covers Phases 0–9.

---

## 1. What was implemented (Phases 0–9)

- **Phase 0:** environment inspection, implementation plan, feature checklist.
- **Phase 1:** requirements, architecture, database design, API contract (design docs).
- **Phase 2 (code):**
  - Typed config from environment (`app/core/config.py`).
  - JSON structured logging (`app/core/logging.py`).
  - Domain exceptions (`app/core/exceptions.py`).
  - Argon2 password hashing + JWT helpers (`app/core/security.py`).
  - SQLAlchemy 2.x models for all 12 tables with DB constraints (`app/models/`).
  - Alembic migrations (`backend/alembic/`), verified drift-free.
  - Repository layer with pagination, sorting, and **row locking** (`app/repositories/`).
  - **InventoryService** — the transactional gateway for all stock changes
    (`app/services/inventory.py`).
  - Idempotent development seed (`app/seed.py`).
  - Test suite: 23 tests incl. **real-PostgreSQL concurrency tests** (`backend/tests/`).
- **Phase 3 (code):**
  - **OrderService** with an explicit state machine (`app/services/orders.py`).
  - Order creation with validated lines, computed totals, and **idempotency keys**.
  - `place` / `reserve` / `cancel` / `fulfill` transitions, each writing
    `order_status_history`, `audit_events`, and (where stock moves) ledger rows.
  - Reservation via **SAVEPOINT** so a failed reservation leaves the order `PLACED`
    and retryable instead of losing data.
  - `OrderRepository` with `SELECT ... FOR UPDATE` on the order row
    (`app/repositories/orders.py`).
  - 20 order tests: state transitions, reservation/oversell, idempotency (incl.
    concurrent duplicate keys), and lifecycle reconciliation.
- **Phase 4 (code):**
  - Pydantic request/response schemas for every resource (`app/schemas/`).
  - `AuthService`, `UserService`, `CatalogService`, `DashboardService` (`app/services/`).
  - `UserRepository` / `RoleRepository`, `DashboardRepository` (`app/repositories/`).
  - **`get_db` unit-of-work dependency**: one session per request, commit on success,
    rollback on error (`app/db/session.py`).
  - JWT auth (`POST /api/v1/auth/login`, `GET /api/v1/auth/me`) + `get_current_user`
    dependency (`app/dependencies/auth.py`).
  - **RBAC** via `require_roles(...)` — Administrator implicitly satisfies every role.
  - Thin versioned routers under `app/api/v1/` (products, warehouses, inventory, orders,
    dashboard, users, health) — 24 documented paths.
  - **Uniform error envelope** `{"error": {code, message, details, request_id}}` with
    domain-exception → HTTP status mapping (`app/api/errors.py`).
  - `RequestContextMiddleware` assigns/propagates an `X-Request-ID` used in logs + errors.
  - `create_app()` factory with CORS + lifespan (`app/main.py`).
  - 36 API tests across auth, authz, catalogue, inventory, and orders.
- **Phase 5 (code):**
  - Vite + React 19 + TypeScript SPA (`frontend/`) with plain CSS (no UI library).
  - **API client** (`src/api/client.ts`): typed `fetch` wrapper, JWT header injection,
    storage-probe fallback, `ApiError` carrying the server's error `code`.
  - **Auth context** (`src/auth/`): login/logout, session restore via `/auth/me`, 401
    auto-logout hook, role helpers (Administrator satisfies all roles).
  - TanStack **QueryClient** for server state: loading/empty/error/refetch per page —
    no polling, no global store.
  - Pages: Login, Dashboard (real metrics), Products, Warehouses, Inventory
    (receipts/adjustments), Movements (ledger), Orders, Order detail (lifecycle
    actions + history timeline), Users (admin-only), 404.
  - RBAC reflected in the UI (buttons hidden without the role) but always re-checks
    server-side responses — the API is the source of truth.
- **Phase 6 (code):**
  - **Vitest + React Testing Library** suite (24 tests): API client (query building,
    bearer header, error-envelope parsing, 401 hook), auth context (login, session
    restore, admin role override), pagination/status badge/error-banner components,
    and formatting helpers.
  - jsdom storage is flaky in this environment → the client probes `localStorage` and
    falls back to an in-memory token (also hardening for private-mode browsers).
- **Phase 7 (docs):**
  - `docs/OPERATIONS.md`: migration workflow + drift rule, `pg_dump`/`pg_restore`
    commands, health-probe semantics, log/correlation-id tracing, config table and
    production guards, and the explicit **rate-limiting decision** (not justified for
    an internal B2B threat profile; belongs at the proxy when it is).
- **Phase 8 (code + docs):**
  - `backend/Dockerfile` (slim Python, `requirements.lock.txt`, runs
    `alembic upgrade head` + idempotent seed + uvicorn) and
    `frontend/Dockerfile` (multi-stage: `npm ci` → Vite build → Nginx that serves the
    SPA and proxies `/api` to the `api` service), plus `docker-compose.yml`
    `--profile full` (`db` always; `api`/`web` on demand).
  - Root `README.md` with quick start, seeded accounts, test commands, doc map.
  - Docker Hub's CDN is unreachable in this environment (EOF on every blob pull), so
    container builds could not be *executed* here — recorded honestly as ADR-0016 and
    `FEATURE_STATUS.md` shows those two rows as **Blocked (build)**, not Done.
- **Phase 9 (measured):**
  - `backend/scripts/benchmark.py` measures real numbers on the disposable test DB:
    single-writer receipts **72.3 ops/s** (p50 14.5 ms), and 25-thread contention on one
    hot SKU row — 100 attempts, **exactly 10 successful reservations** (=100 stock ÷
    10 qty, no overselling), p50 117 ms / p95 627 ms per attempt under lock queueing.
  - `docs/PERFORMANCE.md` records environment, method, numbers, and what they
    deliberately do *not* claim (no production tuning, no multi-node profile).

---

## 2. Why this design

- **One source of truth.** Balances live in one table; the ledger is append-only. Anything else
  would let stock and history disagree.
- **Locks, not prayers.** Correctness under concurrency is guaranteed by the database, not by
  hoping two requests don't overlap.
- **Layered code.** Routes are thin; services own rules and transactions; repositories own
  queries/locking. This makes business rules testable without HTTP and without mocks.
- **DB as the last line of defence.** Even a service bug cannot persist negative stock because
  `CHECK` constraints reject it.

---

## 3. How a request flows (Phase 2 operations)

`receive_stock` (from `InventoryService`):

1. Validate quantity > 0 (`_validate_quantity`).
2. Confirm product and warehouse exist and are active (`_require_active_product/warehouse`).
3. `InventoryRepository.lock_balance` → `INSERT ... ON CONFLICT DO NOTHING` then
   `SELECT ... FOR UPDATE` (row is now exclusively ours until commit).
4. `balance.quantity_on_hand += quantity`.
5. `add_movement(...)` writes a `RECEIPT` ledger row with before/after snapshot — same transaction.
6. `audit.add(...)` records an `audit_events` row.
7. `session.flush()`; the **caller** commits (tests commit explicitly).

`reserve(lines)` (used by the order engine in Phase 3):

1. Validate all lines (positive, no duplicate product/warehouse).
2. Lock **all** balance rows in sorted order (`lock_balances`) — deadlock-safe.
3. Re-check `quantity_available >= requested` for every line against the **locked** values.
4. If any line is short → raise `InsufficientStockError` (with details) → **transaction rolls
   back**, so nothing changed.
5. Otherwise `quantity_reserved += q` for each line and append `RESERVATION` movements.

`place_order` (`OrderService`, Phase 3):

1. `_lock_order_or_raise` → load the order `FOR UPDATE` (serializes transitions on one order).
2. `_assert_transition` → checked against `ALLOWED_TRANSITIONS` (DRAFT→PLACED).
3. `_transition` → set status `PLACED`, append an `order_status_history` row, flush.
4. `with session.begin_nested():` (a **SAVEPOINT**) attempt the reservation.
   - Success → set `reserved_at`, transition to `RESERVED`, write audit row.
   - `InsufficientStockError` → the SAVEPOINT rolls back **only** the reservation; the order
     stays `PLACED` and a `RESERVATION_FAILED` history row is appended. The caller may retry
     with `reserve_order` once stock arrives.

`cancel_order` releases stock when the order was `RESERVED` (writes `RELEASE` movements and
marks `StockReservation.status = RELEASED`) before moving to `CANCELLED`.
`fulfill_order` deducts on-hand (`FULFILL` movements) and marks reservations `FULFILLED`.

### How an HTTP request flows (Phase 4)

Take `POST /api/v1/orders/{id}/place`:

1. `RequestContextMiddleware` reads/creates an `X-Request-ID` and binds it (with the user id
   later) to a `ContextVar` so every log line carries the same request id.
2. FastAPI resolves dependencies: `get_db` opens a session for the request; `get_current_user`
   decodes the JWT and loads the user; `require_roles(ORDER_OPERATOR)` checks membership.
3. The route function validates the body with a Pydantic schema and calls
   `OrderService.place_order(...)` — the route itself contains **no business logic**.
4. The service runs inside the request's transaction (locks, state machine, ledger writes).
5. On return, `get_db` **commits**; if any exception propagates it **rolls back** first.
6. A domain exception (`InsufficientStockError`, `InvalidTransitionError`, …) is turned into the
   JSON error envelope by the registered exception handlers with the right status code.
7. The response schema serialises the order to JSON (enums → strings, `Decimal` → string).

---

## 4. Concepts (plain language, correct terms)

- **Transaction:** a group of statements that commit together or not at all. We use one
  transaction per operation.
- **ACID:** Atomicity, Consistency, Isolation, Durability — the guarantees a transaction gives.
- **Race condition / check-then-act:** two requests read the same value, both pass a check, both
  write → double-spend. Here: overselling stock.
- **`READ COMMITTED`:** PostgreSQL's default isolation. Each statement sees data committed before
  it started. Alone it does **not** stop the race.
- **`SELECT ... FOR UPDATE`:** a pessimistic row lock. A second transaction touching that row
  blocks until the first commits, then re-reads the committed value.
- **Deadlock:** two transactions each hold a lock the other wants. Prevented here by locking rows
  in a fixed order.
- **Idempotency:** doing the same request twice has the same effect as once. Enforced with a
  unique key (Phase 3).
- **Ledger (append-only journal):** an immutable list of stock movements. Current balance =
  sum of ledger deltas; we assert this in tests.
- **Migration:** a versioned, reviewable schema change (Alembic).
- **Repository pattern:** a module that encapsulates queries so services don't write SQL.
- **Argon2:** a modern, memory-hard password hashing algorithm (resistant to GPU cracking).
- **JWT (JSON Web Token):** a signed, self-contained token carrying claims (user id, expiry).
  The server verifies the signature instead of storing a session; it can't be revoked without
  extra infrastructure (a documented limitation).
- **RBAC (Role-Based Access Control):** permissions are attached to roles, and users hold roles.
  Here a `require_roles(...)` dependency gates each route.
- **Dependency injection:** FastAPI resolves declared functions (DB session, current user, role
  check) before the handler, so cross-cutting concerns are composition, not duplication.
- **Unit of work:** one session/transaction per request, committed once at the boundary
  (`get_db`); services participate but don't manage the boundary.
- **Middleware:** cross-cutting code that wraps every request (here: request-id + access logs).

---

## 5. Common bugs and how they were prevented

| Bug | Prevention |
|-----|-----------|
| Overselling (check-then-act) | Lock balance rows with `FOR UPDATE` before validating |
| Negative stock | Service validation **and** `CHECK (quantity_on_hand >= 0)` |
| Reserved > on-hand | Service validation **and** `CHECK (quantity_reserved <= quantity_on_hand)` |
| Partial multi-line reservation | Single transaction; any shortfall raises → rollback |
| Deadlock between two orders | Lock rows in deterministic (product, warehouse) order |
| Duplicate balance rows | `UNIQUE (product_id, warehouse_id)` |
| Case-variant duplicate SKU/email | Unique **functional** indexes on `lower(...)` |
| Ledger/balance drift | Every change writes a ledger row in the same transaction; reconciliation test |
| Money rounding | `NUMERIC`, never `float` |
| Timezone bugs | `TIMESTAMPTZ`, UTC instants |
| Losing a whole order when stock is short | Reserve inside a **SAVEPOINT**; only the reservation rolls back |
| Double fulfillment from two requests | Lock the order row `FOR UPDATE`; re-check state inside the lock |
| Two "create order" requests with the same key | DB `UNIQUE` on `idempotency_key`; on conflict re-query and return the winner |
| Eagerly-loaded collections going stale | Append new child rows through the relationship (`order.history.append(...)`), not a bare `session.add` |
| Totals silently mis-computed | Compute from the exact tuple shape produced by the service (`entry[4]`), verified by an API test asserting the total |
| "Changes disappear" after a request | `get_db` commits on success and rolls back on error, so every request is one transaction |
| `EmailStr` unavailable at import time | Schema uses a plain `str` + `StringConstraints(pattern=...)` — no `email-validator` dependency |
| Lint flagging `Depends(...)` as a default argument | `extend-immutable-calls` for FastAPI callables in `pyproject.toml` (B008) |
| Route count looked wrong after `include_router` | FastAPI 0.143 wraps included routers lazily; verify the contract via `app.openapi()["paths"]`, not `len(app.routes)` |
| Contentions with GIL-bound Python threads | Threads still parallelize the DB wait (I/O releases the GIL); the concurrency test proves correctness, the benchmark measures cost |
| `Dockerfile` builds blocked in this environment | Docker Hub CDN EOF on every blob pull → recorded as ADR-0016; compose config validated instead of pretending it built |
| `os.cpu_count()` vs platform APIs | `platform.processors()` doesn't exist; use `os.cpu_count()` |
| Nginx behind compose DNS | `/api` proxy target is the compose service name (`http://api:8000`), not localhost |

---

## 6. Alternatives and trade-offs

- **Conditional update vs. `FOR UPDATE`:** `UPDATE ... WHERE available >= q` is lock-free and
  faster under contention but makes multi-line atomic reservation and before/after snapshots
  clumsy. We chose `FOR UPDATE` for clarity and auditability.
- **`SERIALIZABLE` isolation:** detects conflicts but needs application retry loops.
- **Native ENUM vs. VARCHAR+CHECK:** ENUM is stricter; VARCHAR+CHECK is far easier to evolve.
- **SQLite for tests:** fast and dependency-free but serializes writes globally and cannot prove
  PostgreSQL locking behaviour — so we test on real PostgreSQL.

---

## 7. Interview questions an interviewer might ask

1. How do you prevent two users from reserving the same stock at once?
2. Why is `READ COMMITTED` alone not enough? What does `FOR UPDATE` change?
3. What is a deadlock, and how does your code avoid one when an order spans two products?
4. How do you guarantee the balance and the ledger never disagree?
5. Why not just check stock in Python and update it later?
6. How would this behave under very high contention on one hot SKU?
7. Why is your SKU uniqueness case-insensitive, and where is that enforced?
8. Why `NUMERIC` for money? What breaks with `float`?
9. How do migrations stay in sync with the models?
10. What does your concurrency test actually prove?
11. Why do you use a SAVEPOINT when placing an order instead of just rolling back?
12. How do you prevent an order from being fulfilled twice?
13. How does idempotency work if two identical requests arrive at the same instant?
14. What is the difference between a reservation and a deduction?
15. How does authentication work end to end — where does the user's identity come from on a request?
16. Where is authorization enforced, and why on the server rather than in the UI?
17. Why return a uniform error envelope instead of letting framework errors leak?
18. Why one database session per request, and who commits?
19. Why keep route handlers thin and put rules in services?
20. What do correlation IDs buy you in production?

---

## 8. Model answers (based on this code)

1. **Prevent concurrent reservation:** In `InventoryService.reserve` we lock the
   `inventory_balances` row with `SELECT ... FOR UPDATE` (`InventoryRepository.lock_balance`),
   then re-check `quantity_available` against the locked value before incrementing
   `quantity_reserved`. The second transaction blocks until the first commits and then sees the
   updated reserved amount, so it fails validation rather than overselling.
2. **Why not `READ COMMITTED` alone:** Under `READ COMMITTED`, two transactions can both read
   `available = 10` and both pass a `>= 10` check before either writes. `FOR UPDATE` serializes
   access to the row so the second can't read stale availability.
3. **Deadlock avoidance:** `lock_balances` iterates `sorted(set(keys))`, so every transaction
   acquires locks in the same global order (`product_id`, then `warehouse_id`). Consistent
   ordering removes the cyclic-wait condition that causes deadlocks.
4. **Balance/ledger consistency:** Every mutation updates the balance and inserts an
   `inventory_movements` row inside one transaction. `test_ledger_totals_match_balance` and a SQL
   reconciliation query assert `sum(Δon_hand) == quantity_on_hand` and
   `sum(Δreserved) == quantity_reserved`.
5. **Why not check-then-update in Python:** That is exactly the vulnerable check-then-act
   pattern; without a lock another transaction can interleave between the check and the write.
6. **High contention:** Writers on the same row queue behind `FOR UPDATE`, limiting throughput
   for that SKU. Mitigations: lock-free conditional updates, shorter transactions, or
   partitioning/sharding hot rows. Documented as a known limitation.
7. **Case-insensitive SKU:** Enforced by a unique functional index on `lower(sku)`
   (`uq_products_sku_lower`); the service also normalises input. Verified by
   `test_duplicate_sku_is_rejected_case_insensitively`.
8. **Money as `NUMERIC`:** Binary floating point cannot represent most decimals exactly
   (`0.1 + 0.2 != 0.3`), causing totals to drift. `NUMERIC(12,2)` is exact.
9. **Migrations in sync:** Models define the schema; Alembic autogenerates the migration. We
   verified `alembic revision --autogenerate` produces an **empty** migration (no drift) after
   `upgrade head`.
10. **What the concurrency test proves:** Two/ five threads with **independent sessions** call
    `reserve` on the same balance row simultaneously (released together by a `threading.Barrier`).
    The invariant `quantity_reserved <= quantity_on_hand` holds and the number of successes
    exactly equals the reserved amount — i.e., the database prevented overselling.
11. **SAVEPOINT on place:** The DRAFT→PLACED transition and its history row must survive even when
    stock is short; only the reservation must be undone. `begin_nested()` issues a SAVEPOINT, so
    an `InsufficientStockError` rolls back just the reservation and the order remains `PLACED`,
    ready to retry. A full rollback would discard the legitimate state change and its audit trail.
12. **No double fulfillment:** `fulfill_order` loads the order `FOR UPDATE`, so a second concurrent
    transition blocks; when it proceeds the order is already `FULFILLED`, and
    `_assert_transition` rejects `FULFILLED → FULFILLED`. The lock-plus-recheck makes the rule
    safe across processes, not just threads.
13. **Concurrent idempotency:** Both requests attempt the insert; the DB `UNIQUE` constraint on
    `idempotency_key` lets exactly one succeed. The loser catches `IntegrityError` inside a
    SAVEPOINT and re-queries the key to return the winner's order, so both callers get the same
    order id and no duplicate is created (`test_concurrent_duplicate_keys_create_one_order`).
14. **Reservation vs deduction:** A reservation only moves quantity between `available` and
    `reserved` (`quantity_on_hand` unchanged) so the goods are held but not yet gone. Fulfillment
    is the deduction: it reduces `quantity_on_hand` and clears `quantity_reserved` when the order
    actually ships.
15. **Authentication end to end:** `POST /auth/login` verifies the password against the stored
    Argon2 hash and issues a signed JWT (`app/core/security.py`) containing the user id and
    expiry. On later requests the client sends `Authorization: Bearer <token>`; the
    `get_current_user` dependency decodes and validates the signature/expiry, loads the user, and
    rejects invalid or missing tokens with `401`. No server-side session state is kept.
16. **Authorization:** Enforced server-side in `app/dependencies/auth.py`. `require_roles(...)`
    builds a dependency that runs before the handler and returns `403` unless the user holds an
    allowed role (Administrator passes every check). The UI may hide buttons, but the API never
    trusts the client — `test_api_authz.py` asserts an Order Operator gets `403` on
    inventory/catalogue writes.
17. **Uniform error envelope:** Unhandled framework errors leak stack-shaped, inconsistent
    payloads and internal details. `app/api/errors.py` maps every `DomainError` to a stable
    `code` + status (e.g. `insufficient_stock`→409, `not_found`→404), validation errors to 422,
    and unexpected errors to a generic 500 — all sharing
    `{"error": {code, message, details, request_id}}` so clients handle failures predictably and
    support can trace them.
18. **Session per request:** `get_db` yields exactly one `Session` for the request's lifetime, so
    the whole request is one transaction — all or nothing. It commits when the handler returns
    cleanly and rolls back if an exception escapes; services only `flush()` and never commit.
    This prevents half-written state and makes error handling uniform.
19. **Thin routes:** Route handlers only translate HTTP ↔ service calls. Business rules live in
    services (and are unit-testable without HTTP), while transactions/locking live there too. The
    API layer stays a thin, replaceable adapter.
20. **Correlation IDs:** `RequestContextMiddleware` assigns or forwards an `X-Request-ID`, stores
    it in a `ContextVar`, and includes it in structured logs and error responses. One id links
    every log line for a request (and can be quoted by a user in a bug report), which is essential
    when requests span multiple services.

---

## 9. Files and functions to study

- `app/services/inventory.py` → `reserve`, `receive_stock`, `adjust_stock`, `_prepare_lines`.
- `app/services/orders.py` → `create_order`, `place_order`, `reserve_order`, `cancel_order`,
  `fulfill_order`, `ALLOWED_TRANSITIONS`, `_apply_reservation`, `_active_reservation_items`.
- `app/repositories/orders.py` → `get(..., for_update=True)`, `add_history`, `list`.
- `app/repositories/inventory.py` → `lock_balance`, `lock_balances`, `add_movement`,
  `ledger_totals`.
- `app/models/inventory.py` → `InventoryBalance.__table_args__` (the CHECK constraints).
- `app/models/enums.py` → `MovementType`, `sql_in`.
- `alembic/versions/aa40a4dcc289_initial_schema.py` → the full schema.
- `tests/test_inventory_correctness.py` and `tests/test_inventory_concurrency.py`.
- `tests/conftest.py` → how the test schema is created from migrations and truncated per test.
- `app/main.py` → `create_app()` (CORS, middleware, handlers, routers).
- `app/api/errors.py` → exception → status/envelope mapping.
- `app/api/middleware.py` → `RequestContextMiddleware` (`X-Request-ID`, access log).
- `app/dependencies/auth.py` → `get_current_user`, `has_role`, `require_roles`.
- `app/dependencies/pagination.py` → `PaginationParams`.
- `app/db/session.py` → `get_db` unit-of-work dependency.
- `app/api/v1/orders.py` → thin order routes (create/place/reserve/cancel/fulfill).
- `app/services/dashboard.py` → aggregate metrics from real queries.
- `tests/test_api_authz.py` → how RBAC is verified at the HTTP boundary.
- `scripts/benchmark.py` → the performance harness (real DB, clean-room seeding, invariant assert).
- `frontend/src/api/client.ts` → fetch wrapper, ApiError, storage probe + memory fallback.
- `frontend/src/auth/AuthProvider.tsx` → session restore, 401 auto-logout.
- `frontend/src/pages/Orders.tsx` + `OrderDetail.tsx` → the state machine in the UI.
- `frontend/src/test/` → Vitest/RTL setup and how storage is shimmed.
- `backend/Dockerfile` + `frontend/Dockerfile` + `frontend/nginx.conf` → container story.
- `docs/OPERATIONS.md` and `docs/PERFORMANCE.md`.

---

## 10. Commands to verify

```powershell
# from repo root — start the database
docker compose up -d db

# from backend/ — activate venv (Windows)
.\.venv\Scripts\Activate.ps1

# apply migrations
alembic upgrade head

# seed development data (idempotent; safe to re-run)
python -m app.seed

# run all tests (against TEST_DATABASE_URL)
python -m pytest

# run only the concurrency tests
python -m pytest tests/test_inventory_concurrency.py

# run the API tests
python -m pytest tests/test_api_auth.py tests/test_api_authz.py tests/test_api_orders.py

# run the API locally (then open http://127.0.0.1:8000/docs)
uvicorn app.main:app --reload

# lint
ruff check app tests

# verify no model/migration drift (should generate an empty revision)
alembic revision --autogenerate -m "drift check"

# run the performance benchmark (writes real numbers to stdout)
python -m scripts.benchmark

# from frontend/
npm run typecheck; npm run lint; npx vitest run; npm run build

# full container stack (docker)
docker compose --profile full up -d --build
```

**Final verified status (2026-10-18):** backend 79/79 tests on real PostgreSQL,
`ruff` clean; frontend 24/24 Vitest tests, `tsc -b` clean, build OK; benchmark run
with recorded numbers; container builds blocked by the environment (ADR-0016).
