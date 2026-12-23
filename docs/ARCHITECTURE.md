# StockFlow — Architecture

> Phase 1 design document. **Proposal — pending approval.**

---

## 1. Architectural Style: Modular Monolith

StockFlow is a **modular monolith**: one deployable backend process with strict internal module
boundaries. This is a deliberate, documented choice.

**Why not microservices?**
- The domain is tightly coupled: reserving stock and changing an order status must happen in one
  ACID transaction against one database. Splitting them would force distributed transactions
  (sagas) with eventual consistency — strictly worse for inventory correctness.
- Operational complexity (service discovery, inter-service auth, distributed tracing, multiple
  pipelines) is unjustified for a single small distributor.
- A monolith lets us prove the *hard* skills (transactions, concurrency, modelling) rather than
  hide them behind infrastructure.

**Module boundaries are enforced by convention and folder structure** so that any module could
later be extracted if a real need appeared.

---

## 2. Component Architecture

```mermaid
flowchart TB
    subgraph Client["Client Layer"]
        Browser["React + TypeScript SPA (Vite)"]
    end

    subgraph Edge["Edge / Runtime"]
        Nginx["Reverse proxy (prod) / Vite dev server"]
    end

    subgraph Backend["Backend — FastAPI (modular monolith)"]
        MW["Middleware: correlation-id, logging, error handler"]
        Routers["API routers /api/v1 (thin)"]
        Deps["Dependencies: auth, RBAC, pagination, db session"]
        Services["Service layer: auth, inventory, orders, dashboard"]
        Schemas["Pydantic schemas (request/response)"]
        Repos["Repository layer (data access)"]
        Models["SQLAlchemy models"]
        Core["Core: config, security, logging, exceptions"]
    end

    subgraph Data["Data Layer"]
        PG[("PostgreSQL 16\nsource of truth")]
    end

    Browser -->|HTTPS JSON| Nginx --> Routers
    Routers --> Deps
    Routers --> Schemas
    Routers --> Services
    Services --> Schemas
    Services --> Repos
    Repos --> Models
    Models --> PG
    MW -. wraps .-> Routers
    Core -. used by .-> Backend
```

---

## 3. Layering Rules

| Layer | Responsibility | Must NOT |
|-------|----------------|----------|
| **API routers** | HTTP mapping, status codes, wiring dependencies | Contain business logic |
| **Dependencies** | Auth, RBAC, pagination params, DB session lifecycle | Contain domain rules |
| **Schemas** | Input validation & output shaping (Pydantic v2) | Touch the DB |
| **Services** | Business rules, transactions, orchestration | Know about HTTP/status codes |
| **Repositories** | Queries, persistence, locking primitives | Contain business policy |
| **Models** | Table mappings + DB-side constraints | Contain request logic |
| **Core** | Config, security primitives, logging, exception types | Depend on routers |

Dependencies point **inward**: routers → services → repositories → models. Services raise
**domain exceptions** (`InsufficientStockError`, `InvalidStateTransitionError`, ...) which a central
exception handler converts into consistent HTTP responses.

---

## 4. Request Flow (example: reserve an order)

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Router /orders/{id}/reserve
    participant D as Deps (JWT + RBAC)
    participant S as OrderService.reserve()
    participant Rep as InventoryRepository
    participant PG as PostgreSQL

    C->>R: POST /api/v1/orders/{id}/reserve
    R->>D: resolve current user + required role
    D-->>R: User(Order Operator) or 401/403
    R->>S: reserve(order_id, actor)
    S->>PG: BEGIN
    S->>Rep: load order FOR UPDATE
    alt invalid state
        S-->>R: InvalidStateTransitionError -> 409
    else valid
        S->>Rep: lock balance rows (ordered) FOR UPDATE
        S->>Rep: check available >= qty for all lines
        alt insufficient
            S->>PG: ROLLBACK
            S-->>R: InsufficientStockError -> 409
        else ok
            S->>Rep: update reserved + insert ledger rows
            S->>Rep: set status RESERVED + history row
            S->>PG: COMMIT
            S-->>R: Order
        end
    end
    R-->>C: 200 OrderResponse
```

---

## 5. Transaction Boundaries

| Operation | Transaction scope | Isolation | Locking |
|-----------|-------------------|-----------|---------|
| Receipt / adjustment | balance update + ledger row | READ COMMITTED | `SELECT ... FOR UPDATE` on the balance row |
| Reserve order | all lines: balance updates + ledger + status | READ COMMITTED | `FOR UPDATE` on balance rows, **ordered** |
| Release order | balance updates + ledger + status | READ COMMITTED | same |
| Fulfil order | balance updates + ledger + status | READ COMMITTED | same |
| Place order | status + history (+ reserve attempt) | READ COMMITTED | order row `FOR UPDATE` |

- One HTTP request = **one transaction**, owned by the service layer. Commits happen once, at the
  end; any raised exception triggers rollback.
- **Isolation is `READ COMMITTED`** (PostgreSQL default) combined with explicit row locks.
  Rationale: we lock the exact rows we mutate, so `READ COMMITTED` is sufficient and avoids the
  retry loops `SERIALIZABLE` would require. Documented in DECISIONS.
- Multiple balance rows for one order are locked in a **deterministic order**
  (`ORDER BY product_id, warehouse_id`) to avoid deadlocks between concurrent orders.

---

## 6. Concurrency & Correctness (the core of this project)

**The race condition:** reading `available = on_hand - reserved`, validating `available >= qty` in
Python, then writing `reserved = reserved + qty` is unsafe. Two concurrent transactions can both
read `available = 10`, both pass the check for `qty = 10`, and both write — committing
`reserved = 20 > on_hand = 10` (oversell). This is the classic **read-modify-write / check-then-act**
race under `READ COMMITTED`.

**Chosen solution — pessimistic row locking:**
1. `SELECT ... FROM inventory_balances WHERE (product,warehouse) IN (...) ORDER BY ... FOR UPDATE`.
2. Validate `available` for every line in the (now locked) rows.
3. Update `reserved`/`on_hand` and insert ledger rows.
4. Commit.

Because the rows are locked, a second concurrent transaction blocks at step 1 until the first
commits, then re-reads the committed values and correctly fails validation.

**Defence in depth:**
- DB `CHECK (on_hand >= 0)`, `CHECK (reserved >= 0)`, `CHECK (reserved <= on_hand)` — even a buggy
  service cannot persist an invalid state.
- UNIQUE `(product_id, warehouse_id)` — one authoritative balance row per pair.

**Alternative considered:** atomic conditional update
`UPDATE inventory_balances SET reserved = reserved + :q WHERE ... AND on_hand - reserved >= :q`
and inspect rowcount. This is lock-free and higher-throughput, but makes it awkward to (a) capture
before/after snapshots for the ledger and (b) reserve multi-line orders atomically with a single
clear validation. We choose `FOR UPDATE` for clarity and auditability, and discuss the conditional
update as a scaling alternative.

**Limitations:** `FOR UPDATE` serializes writers on a hot (product,warehouse) row, capping write
throughput per row. Under extreme contention a queue forms. Lock timeouts / statement timeouts and
partitioning or the conditional-update approach would be the next steps. Documented honestly.

---

## 7. Idempotency for Order Placement

- Client sends `Idempotency-Key` header (or `idempotency_key` body field) when creating a draft.
- `orders.idempotency_key` has a **UNIQUE** constraint (nullable — only enforced when present).
- On create: try insert; on unique violation, fetch and return the existing order (`200`) instead
  of erroring, so retries are safe.
- This makes placement/creation **idempotent**: the database, not application memory, is the
  arbiter of "already processed".
- Limitation: keys are never expired automatically in v1; a cleanup job could prune old keys.

---

## 8. Security Architecture

| Concern | Approach |
|---------|----------|
| Password storage | Argon2id hashing (salted, per-password) |
| Auth token | JWT (HS256), short-lived access token, `sub` = user id |
| Secret management | `SECRET_KEY` from environment; `.env` git-ignored; `.env.example` provided |
| Transport assumption | TLS terminated at the proxy in a real deployment |
| Authorization | Role checks via a dependency; **server-side only** |
| SQL injection | SQLAlchemy parameterized queries / bound params |
| Error leakage | Central handler returns safe messages; stack traces only in logs |
| CORS | Explicit allowed origins from config (dev: localhost:5173) |

### RBAC matrix (enforced in backend)
| Capability | Administrator | Inventory Manager | Order Operator |
|-----------|:---:|:---:|:---:|
| Manage users/roles | ✅ | ❌ | ❌ |
| Manage products | ✅ | ✅ | ❌ |
| Manage warehouses | ✅ | ✅ | ❌ |
| Receive / adjust stock | ✅ | ✅ | ❌ |
| View balances / ledger | ✅ | ✅ | ✅ |
| Create / place / cancel orders | ✅ | ❌ | ✅ |
| Fulfil orders | ✅ | ✅ | ✅ |
| View dashboard | ✅ | ✅ | ✅ |

> Note: `Administrator` implicitly holds all capabilities (wildcard).

---

## 9. Error Handling & Response Contract

Central exception handlers map domain exceptions to HTTP:

| Domain exception | HTTP | `error.code` |
|------------------|------|--------------|
| `NotFoundError` | 404 | `not_found` |
| `ValidationError` | 422 | `validation_error` |
| `ConflictError` (e.g. duplicate SKU) | 409 | `conflict` |
| `InsufficientStockError` | 409 | `insufficient_stock` |
| `InvalidStateTransitionError` | 409 | `invalid_transition` |
| `AuthenticationError` | 401 | `unauthenticated` |
| `AuthorizationError` | 403 | `forbidden` |
| Unexpected | 500 | `internal_error` |

Uniform body:
```json
{ "error": { "code": "insufficient_stock",
             "message": "Insufficient available stock",
             "details": [{"product_id": 3, "warehouse_id": 1, "requested": 5, "available": 2}],
             "request_id": "b0f1..." } }
```

---

## 10. Observability

- **Correlation ID**: middleware reads `X-Request-ID` or generates one; stored in a `contextvar`,
  logged on every record, and echoed in the response header and error bodies.
- **Structured logs**: JSON lines with timestamp, level, logger, message, request_id, user_id,
  method, path, status, duration_ms.
- **Health**: `/api/v1/health` (liveness, no dependencies) and `/api/v1/health/ready` (checks DB
  with `SELECT 1`, returns 503 if unavailable).
- **Config validation**: settings validated at startup; the app refuses to start with missing
  required config.

---

## 11. Technology Choice Justifications

| Choice | Why |
|--------|-----|
| FastAPI | Async, first-class Pydantic validation, auto OpenAPI — ideal for a typed REST API |
| SQLAlchemy 2.x | Mature ORM + Core for explicit locking/SQL when needed; typed `Mapped[]` models |
| PostgreSQL | Real transactional guarantees, `FOR UPDATE`, `CHECK`/partial indexes — needed for correctness |
| Alembic | Versioned, reviewable schema evolution |
| React + TS + Vite | Type-safe component UI, fast dev loop, easy testing |
| TanStack Query | Clean loading/error/empty states without hand-rolled fetch state |
| No Redis (v1) | No requirement justifies it; correctness must not depend on a cache |

---

## 12. Deployment Topology (local, Phase 8)

```mermaid
flowchart LR
    Dev["Developer"] -->|docker compose up| Compose
    subgraph Compose["docker-compose"]
        Web["web (frontend)\n:none/exposed"]
        Api["api (FastAPI)\n:8000"]
        Db[("db (postgres:16)\nvolume: pgdata")]
        Api --> Db
        Web --> Api
    end
```
- Dev profile: `db` + `api` in Compose, frontend on host Vite (`:5173`) for fast HMR.
- Full profile: `web` container (Nginx serving the built SPA) added.
- Named volume `pgdata` persists the dev database across restarts.
