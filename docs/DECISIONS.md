# StockFlow — Architectural Decisions (ADR log)

Short, dated records of decisions and their trade-offs. Newest first.
Format: **Context → Decision → Consequences → Alternatives considered.**

---

## ADR-0016 — Ship Dockerfiles/Compose even though image builds are blocked in this environment
**Context:** Docker Hub's CDN is unreachable from this network: every image-blob download
(`python`, `node`, `nginx`, and previously `postgres:16`) fails with `EOF` from
`production.cloudfront.docker.com`. The Dockerfiles therefore cannot be built on this
machine; only cached images (e.g. `postgres:15`) work.
**Decision:** Still ship a standard backend Dockerfile, a multi-stage frontend Dockerfile
(Vite build → Nginx serving the SPA and proxying `/api`), and a `full` profile in Compose
(`docker compose --profile full up --build`). Compose is verified via
`docker compose config`; host-side equivalents of every in-image step (pip install,
alembic, seed, uvicorn, `npm ci`/`npm run build`) are verified on this machine and record
test evidence. The limitation is stated in `KNOWN_LIMITATIONS.md` rather than removing
the deployment option, so a machine with registry access builds it trivially.
**Consequences:** Full-stack container verification is incomplete here — blocked, not
hidden. `docker compose up -d db` (cached image) still runs everything relied on by the
test suite.
**Alternatives:** Omit Dockerfiles entirely (hides the deployment story); replace base
images with unavailable alternatives (no local runtime images exist to mirror).

---

## ADR-0015 — One database transaction per request (`get_db` unit of work)
**Context:** Every HTTP request touches several repositories/services. If each committed
independently, a mid-request failure could leave partially persisted state.
**Decision:** A `get_db` dependency yields a single `Session` for the whole request, commits once
when the handler returns, rolls back on any exception, and always closes it. Services call
`flush()` but never `commit()`.
**Consequences:** Request handling is atomic and error handling is uniform; a failure never leaves
half-written rows. Long-running handlers hold a transaction open longer, so handlers stay short.
**Alternatives:** Committing inside each service (partial writes on failure, duplicated control);
session-per-repository (loses atomicity across modules).

---

## ADR-0014 — Uniform error envelope with domain-exception mapping
**Context:** Framework-default errors leak internal shapes and are inconsistent across endpoints.
**Decision:** Registered exception handlers map every `DomainError` to a stable machine `code`
plus HTTP status (e.g. `insufficient_stock`→409, `not_found`→404), validation errors to 422, and
unexpected errors to a generic 500 — all as
`{"error": {code, message, details, request_id}}`.
**Consequences:** Clients branch on a stable `code`, not on prose or status alone; the envelope
carries the correlation id for support. Internal messages are hidden for 500s.
**Alternatives:** Let FastAPI's default `detail` leak (inconsistent, over-shares); return domain
errors as 200 with an error field (breaks HTTP semantics).

---

## ADR-0013 — Email validated with `StringConstraints`, not `EmailStr`
**Context:** `pydantic.EmailStr` requires the optional `email-validator` package, which is not
installed here (kept the dependency surface small).
**Decision:** Define a shared `Email` annotated type in `app/schemas/common.py` using a regex
`pattern` + length/`to_lower_whitespace` constraints, and rely on the DB's `lower(email)` unique
index for canonicalisation.
**Consequences:** No extra dependency; input is lowercased/stripped consistently. Validation is
less RFC-complete than `email-validator` — acceptable for a portfolio project and documented.
**Alternatives:** Add `email-validator` (one more dep, better validation — could be added later);
skip validation entirely (rejected).

---

## ADR-0012 — Stateless JWT auth + role-based authorization dependencies
**Context:** The API needs authentication and per-endpoint authorization without server session
state, and must not trust the client.
**Decision:** Login verifies an Argon2 hash and returns a signed, expiring JWT. `get_current_user`
validates the token and loads the user; `require_roles(...)` builds a dependency that returns 403
unless the user holds an allowed role (Administrator satisfies all). Authorization is enforced on
the server for every protected route.
**Consequences:** Horizontally scalable (no session store); the UI may hide actions but the API is
the source of truth. Tokens can't be revoked before expiry without extra infrastructure — a
documented limitation.
**Alternatives:** Server sessions (stateful, needs a store); auth logic inline in each route
(duplicated, error-prone).

---

## ADR-0011 — SAVEPOINT for the reservation attempt during `place`
**Context:** Placing an order must record the DRAFT→PLACED transition even when stock is
insufficient, but the failed reservation must not pollute the transaction.
**Decision:** Wrap the reservation in `session.begin_nested()` (a SAVEPOINT). On
`InsufficientStockError` the savepoint is rolled back, the order stays `PLACED`, and a
`RESERVATION_FAILED` history row is written. Stock can arrive later and `reserve_order` retries.
**Consequences:** No data loss on a shortfall; the order is observable and recoverable rather than
requiring the client to recreate it. Slightly more complex control flow than a plain rollback.
**Alternatives:** Roll back the whole transaction (loses the placed order); reserve first and
place after (couples two concerns and complicates retry).

---

## ADR-0010 — Idempotent order creation via a DB `UNIQUE` key
**Context:** Clients retry on timeouts; without protection a retry creates a duplicate order.
**Decision:** `orders.idempotency_key` is `UNIQUE` (nullable). `create_order` first looks up the
key; on a race the losing insert catches `IntegrityError` inside a SAVEPOINT and re-queries the
winner, returning `(order, replayed=True)`.
**Consequences:** Retries are safe and return the same order; the guarantee is enforced by the
database, not by application timing. Keys are optional (NULLs are allowed and not deduplicated).
**Alternatives:** In-memory dedupe (lost on restart, not multi-process safe); a separate
`idempotency_keys` table (more moving parts than needed here).

---

## ADR-0009 — Use PostgreSQL 15 locally (image availability)
**Context:** The design targets PostgreSQL 16, but the container registry CDN failed
repeatedly (`EOF`) while pulling `postgres:16`/`postgres:16-alpine` in this environment.
A local `postgres:15` image was already present.
**Decision:** Make the compose image configurable via `POSTGRES_IMAGE` (default
`postgres:16`) and set `POSTGRES_IMAGE=postgres:15` in the local, git-ignored `.env`.
**Consequences:** All code uses standard SQL/features available in both versions; tests and
reconciliation pass on 15.18. A clean machine with registry access will pull 16 by default.
**Alternatives:** Block the whole project on a network issue (rejected); switch to SQLite
(rejected — cannot demonstrate real row-locking concurrency).

---

## ADR-0008 — `SELECT ... FOR UPDATE` row locking for inventory
**Context:** Stock changes validate availability and then write. Under `READ COMMITTED`,
a naive check-then-act allows overselling (two transactions reading the same availability).
**Decision:** Lock the `inventory_balances` row(s) with `SELECT ... FOR UPDATE` before
validating and mutating; lock multiple rows in a deterministic order (`product_id`,
`warehouse_id`). Back this with DB `CHECK` constraints as defence in depth.
**Consequences:** Correct under concurrency; writers on a hot (product,warehouse) row
serialize, capping per-row write throughput. Deadlocks avoided by consistent lock ordering.
**Alternatives:** Atomic conditional `UPDATE ... WHERE available >= q` (lock-free, higher
throughput, but awkward for multi-line atomic reservation and before/after snapshots);
`SERIALIZABLE` isolation (needs retry loops).

---

## ADR-0007 — `INSERT ... ON CONFLICT DO NOTHING` before locking a balance
**Context:** Two transactions may race to create the first balance row for a new
(product, warehouse) pair.
**Decision:** Ensure the row exists with a PostgreSQL upsert (`ON CONFLICT DO NOTHING` on the
unique pair), then `SELECT ... FOR UPDATE` it. The upsert never fails on a race; the lock
serializes writers.
**Consequences:** Balance rows are created lazily and safely on first touch.
**Alternatives:** `SELECT` then `INSERT` with exception retry (more code, more failure modes).

---

## ADR-0006 — VARCHAR + CHECK constraints instead of native PostgreSQL ENUMs
**Context:** Order/movement/reservation statuses are a fixed set today but may grow.
**Decision:** Store statuses as `VARCHAR` with `CHECK (col IN (...))`, mirrored by Python
`StrEnum` values.
**Consequences:** Adding a value is a simple constraint change (`DROP`/`ADD CHECK`) rather
than an `ALTER TYPE` migration; invalid values are still rejected by the DB.
**Alternatives:** Native `ENUM` (stricter, but migrations to add values are painful).

---

## ADR-0005 — Functional unique indexes for case-insensitive email and SKU
**Context:** `Admin@x.com` and `admin@x.com` must not both exist; same for SKUs.
**Decision:** Unique indexes on `lower(email)` and `lower(sku)`; services also normalise on
write.
**Consequences:** Uniqueness is enforced by the database regardless of calling code.
**Alternatives:** `citext` extension (extra dependency); enforced only in application code
(weaker).

---

## ADR-0004 — BigDecimal-style `NUMERIC` for money, integer quantities
**Context:** Floating point cannot represent money exactly.
**Decision:** `NUMERIC(12,2)`/`NUMERIC(14,2)` for prices and totals; `INTEGER` for stock
quantities.
**Consequences:** Exact arithmetic; unit counts only (fractional units would need a schema
change).
**Alternatives:** `FLOAT`/`DOUBLE` (rejected — rounding errors).

---

## ADR-0003 — Timestamps as `TIMESTAMPTZ`
**Context:** Multiple warehouses/regions; ambiguous naive timestamps cause bugs.
**Decision:** All timestamps are `TIMESTAMP WITH TIME ZONE`, stored as UTC instants.
**Consequences:** Unambiguous ordering and display; clients convert for display.

---

## ADR-0002 — Layered modules: routers → schemas → services → repositories → models
**Context:** Business logic must remain testable and framework-agnostic.
**Decision:** Thin HTTP layer; domain exceptions; services own transactions; repositories own
queries and locking; models own table mapping.
**Consequences:** Services can be unit/integration-tested without HTTP; the API layer stays
small. Slightly more boilerplate than "logic in routes".
**Alternatives:** Fat routers (rejected — untestable, duplicated validation).

---

## ADR-0001 — Modular monolith over microservices
**Context:** Reservation + order state changes must be one ACID transaction.
**Decision:** A single FastAPI service with strict internal module boundaries.
**Consequences:** Strong consistency, simple operations; a real scale-out need would mean
extracting modules later, not now.
**Alternatives:** Microservices (rejected — distributed transactions/sagas would make
inventory correctness harder, with no current scaling requirement).
