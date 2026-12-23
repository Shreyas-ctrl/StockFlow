# StockFlow — Database Design

> Phase 1 design document. **Proposal — pending approval.**
> Target: PostgreSQL 16. All constraints below are intended to be enforced **in the database**.

---

## 1. Design Principles

1. **Relational source of truth** — no external store owns stock or orders.
2. **Normalized (3NF)** for reference/transaction data; denormalized **snapshot** columns allowed
   only where they improve auditability (`*_after` in the ledger, price snapshots on order lines).
3. **The database is the last line of defence** — FK, CHECK, UNIQUE, NOT NULL enforce invariants
   even if application code has a bug.
4. **Append-only ledger** — `inventory_movements` and `order_status_history` are never updated or
   deleted; correctness is reconstructable from them.
5. **Soft delete** for `products` / `warehouses` via `is_active` to preserve historical references.

---

## 2. Entity–Relationship Diagram

```mermaid
erDiagram
    ROLES ||--o{ USER_ROLES : grants
    USERS ||--o{ USER_ROLES : has
    USERS ||--o{ ORDERS : creates
    USERS ||--o{ INVENTORY_MOVEMENTS : performs
    USERS ||--o{ AUDIT_EVENTS : triggers
    USERS ||--o{ ORDER_STATUS_HISTORY : changes

    PRODUCTS ||--o{ INVENTORY_BALANCES : stocked_as
    WAREHOUSES ||--o{ INVENTORY_BALANCES : stores
    PRODUCTS ||--o{ INVENTORY_MOVEMENTS : moved
    WAREHOUSES ||--o{ INVENTORY_MOVEMENTS : at

    ORDERS ||--o{ ORDER_ITEMS : contains
    ORDERS ||--o{ ORDER_STATUS_HISTORY : logs
    PRODUCTS ||--o{ ORDER_ITEMS : ordered
    WAREHOUSES ||--o{ ORDER_ITEMS : sourced_from
    ORDER_ITEMS ||--o| STOCK_RESERVATIONS : reserves
    PRODUCTS ||--o{ STOCK_RESERVATIONS : of
    WAREHOUSES ||--o{ STOCK_RESERVATIONS : at
    ORDER_ITEMS ||--o{ INVENTORY_MOVEMENTS : references

    ROLES {
        bigint id PK
        varchar name UK
        varchar description
        timestamptz created_at
    }
    USERS {
        bigint id PK
        varchar email UK
        varchar password_hash
        varchar full_name
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    USER_ROLES {
        bigint user_id PK,FK
        bigint role_id PK,FK
    }
    PRODUCTS {
        bigint id PK
        varchar sku UK
        varchar name
        text description
        numeric unit_price
        varchar unit_of_measure
        int low_stock_threshold
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    WAREHOUSES {
        bigint id PK
        varchar code UK
        varchar name
        varchar city
        varchar country
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    INVENTORY_BALANCES {
        bigint id PK
        bigint product_id FK,UK
        bigint warehouse_id FK,UK
        int quantity_on_hand
        int quantity_reserved
        timestamptz created_at
        timestamptz updated_at
    }
    INVENTORY_MOVEMENTS {
        bigint id PK
        bigint product_id FK
        bigint warehouse_id FK
        varchar movement_type
        int quantity_delta_on_hand
        int quantity_delta_reserved
        int on_hand_after
        int reserved_after
        varchar reference_type
        bigint reference_id
        bigint order_item_id FK
        varchar reason
        bigint actor_user_id FK
        varchar request_id
        timestamptz created_at
    }
    ORDERS {
        bigint id PK
        varchar order_number UK
        varchar customer_name
        varchar customer_email
        varchar status
        numeric total_amount
        varchar idempotency_key UK
        bigint created_by FK
        timestamptz placed_at
        timestamptz reserved_at
        timestamptz fulfilled_at
        timestamptz cancelled_at
        timestamptz created_at
        timestamptz updated_at
    }
    ORDER_ITEMS {
        bigint id PK
        bigint order_id FK
        bigint product_id FK
        bigint warehouse_id FK
        int quantity
        numeric unit_price
        numeric line_total
        timestamptz created_at
    }
    STOCK_RESERVATIONS {
        bigint id PK
        bigint order_item_id FK,UK
        bigint product_id FK
        bigint warehouse_id FK
        int quantity
        varchar status
        timestamptz created_at
        timestamptz released_at
        timestamptz fulfilled_at
    }
    ORDER_STATUS_HISTORY {
        bigint id PK
        bigint order_id FK
        varchar from_status
        varchar to_status
        bigint changed_by FK
        varchar reason
        varchar request_id
        timestamptz created_at
    }
    AUDIT_EVENTS {
        bigint id PK
        bigint actor_user_id FK
        varchar action
        varchar entity_type
        bigint entity_id
        jsonb metadata
        varchar request_id
        timestamptz created_at
    }
```

---

## 3. Table Purposes & Key Constraints

### 3.1 `roles`
Reference table for the three roles. **`name` UNIQUE**. Seeded, rarely changes.

### 3.2 `users`
Accounts. **Email uniqueness is case-insensitive** via a functional unique index on
`lower(email)`. `password_hash` stores Argon2 output (never plaintext). `is_active` supports
deactivation instead of deletion.

### 3.3 `user_roles`
Many-to-many join. **PK `(user_id, role_id)`** prevents duplicate grants.
`ON DELETE CASCADE` from users; `RESTRICT` from roles (can't delete a role in use).

### 3.4 `products`
`sku` unique + case-insensitive (functional unique index `lower(sku)`).
`CHECK (unit_price >= 0)`, `CHECK (low_stock_threshold >= 0)`. `is_active` soft delete.

### 3.5 `warehouses`
`code` UNIQUE. `is_active` soft delete.

### 3.6 `inventory_balances` — **the concurrency-critical table**
One row per `(product_id, warehouse_id)`; **UNIQUE** enforces this.
```sql
CHECK (quantity_on_hand >= 0)
CHECK (quantity_reserved >= 0)
CHECK (quantity_reserved <= quantity_on_hand)
```
These CHECKs make negative stock / over-reservation **impossible to persist**, independent of
service logic. All mutations lock this row `FOR UPDATE`.

### 3.7 `inventory_movements` — **immutable ledger**
Append-only (no UPDATE/DELETE in the app; optionally revoked at the DB role level later).
Each row records the signed deltas **and** the resulting `on_hand_after` / `reserved_after`
snapshot captured while the balance row was locked (so snapshots are consistent).
`CHECK (quantity_delta_on_hand <> 0 OR quantity_delta_reserved <> 0)` — a movement must change
something.

**Ledger semantics per operation:**

| `movement_type` | Δ on_hand | Δ reserved | Invariant after |
|-----------------|-----------|------------|-----------------|
| `RECEIPT` | `+q` | `0` | on_hand ↑ |
| `ADJUSTMENT` | `±q` | `0` | on_hand `>= 0` |
| `RESERVATION` | `0` | `+q` | reserved `<=` on_hand |
| `RELEASE` | `0` | `-q` | reserved `>= 0` |
| `FULFILLMENT` | `-q` | `-q` | on_hand `>= 0`, reserved `>= 0` |

Balance and ledger must satisfy, for every `(product, warehouse)`:
`sum(Δon_hand) == on_hand` and `sum(Δreserved) == reserved`. This is asserted by the
**reconciliation test**.

### 3.8 `orders`
`order_number` UNIQUE (human-readable, e.g. `SO-2026-000123`). `status` constrained by CHECK to
the six states. `idempotency_key` UNIQUE (nullable) — the DB enforces at-most-once creation.
`customer_email` optional, validated at the API. `total_amount` is a stored snapshot of line totals.
Timestamps capture each lifecycle milestone.

### 3.9 `order_items`
`CHECK (quantity > 0)`, `CHECK (unit_price >= 0)`. `unit_price` is a **snapshot** at order time
(prices change later; history must not). `UNIQUE (order_id, product_id, warehouse_id)` prevents
duplicate lines for the same product from the same warehouse.

### 3.10 `stock_reservations`
One row per reserved `order_item` (**UNIQUE `order_item_id`**). `status` ∈
`{ACTIVE, RELEASED, FULFILLED}`. Created on reserve, transitioned on release/fulfil. Gives a
queryable view of currently held stock.

### 3.11 `order_status_history`
Append-only audit of every transition: `from_status`, `to_status`, `changed_by`, optional `reason`.

### 3.12 `audit_events`
General security/operations trail: who did what to which entity, with JSONB metadata and the
correlation id.

---

## 4. Indexes (tied to real access patterns)

| Table | Index | Serves |
|-------|-------|--------|
| `users` | unique `lower(email)` | login lookup |
| `products` | unique `lower(sku)` | SKU uniqueness + lookup |
| `products` | `(is_active)`, `(name)` | catalogue filter/search |
| `warehouses` | unique `(code)` | lookup |
| `inventory_balances` | unique `(product_id, warehouse_id)` | balance lookup + locking |
| `inventory_balances` | `(warehouse_id)` | dashboard "stock by warehouse" |
| `inventory_movements` | `(product_id, warehouse_id, created_at DESC)` | per-item history |
| `inventory_movements` | `(created_at DESC)` | recent movements / dashboard |
| `inventory_movements` | `(reference_type, reference_id)` | trace to an order |
| `orders` | unique `(order_number)`, unique `(idempotency_key)` | lookup/idempotency |
| `orders` | `(status)`, `(created_at DESC)` | order list filters |
| `order_items` | `(order_id)`, `(product_id)`, `(warehouse_id)` | joins/aggregations |
| `stock_reservations` | unique `(order_item_id)`, `(status)` | reservation queries |
| `order_status_history` | `(order_id, created_at)` | order timeline |
| `audit_events` | `(entity_type, entity_id)`, `(actor_user_id)`, `(created_at DESC)` | audit queries |

Indexes are added **because a query needs them**; Phase 9 re-verifies against actual query plans.

---

## 5. How Each Operation Mutates the Database

All operations lock the relevant balance row(s) `FOR UPDATE` first.

| Operation | `inventory_balances` | `inventory_movements` | Other |
|-----------|----------------------|-----------------------|-------|
| **Receive stock** | `on_hand += q` | `RECEIPT, +q, 0` | audit_event |
| **Adjust stock** | `on_hand += ±q` | `ADJUSTMENT, ±q, 0` | audit_event (reason required) |
| **Place order** | — | — | `orders.status DRAFT→PLACED`, history row |
| **Reserve order** | `reserved += q` (per line) | `RESERVATION, 0, +q` | `stock_reservations` ACTIVE, status→RESERVED |
| **Cancel (from RESERVED)** | `reserved -= q` | `RELEASE, 0, -q` | reservations RELEASED, status→CANCELLED |
| **Cancel (from DRAFT/PLACED)** | — | — | reservations none, status→CANCELLED |
| **Fulfil order** | `on_hand -= q; reserved -= q` | `FULFILLMENT, -q, -q` | reservations FULFILLED, status→FULFILLED |

---

## 6. Transaction & Locking Strategy (PostgreSQL)

- **Isolation:** `READ COMMITTED` (default) + explicit `SELECT ... FOR UPDATE` on mutated rows.
- **Lock ordering:** when an operation touches multiple balances (multi-line order), lock them in
  `ORDER BY product_id, warehouse_id` to prevent deadlocks between concurrent orders.
- **Atomicity:** balance update, ledger insert, reservation/status change, and history all occur in
  one transaction; any error rolls the whole thing back.
- **Why not just CHECK constraints alone?** They prevent persisting bad states but would surface as
  raw integrity errors rather than clean domain errors; we validate under lock *and* keep CHECKs as
  defence in depth.
- **Why not `SERIALIZABLE`?** It would detect conflicts but require client/server retry loops;
  targeted row locks are simpler and sufficient here.

---

## 7. Data Type & Key Choices

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Primary keys | `BIGINT` identity (surrogate) | Compact, ordered, fast FKs/indexes |
| Public identifiers | `order_number` string | Human/ticket-friendly, not a surrogate key |
| Money | `NUMERIC(12,2)` / `(14,2)` | Exact decimal arithmetic, never float |
| Quantities | `INTEGER` | Unit counts; change to NUMERIC only if fractional units needed |
| Timestamps | `TIMESTAMPTZ` | Store UTC instants, avoid timezone ambiguity |
| Enums | `VARCHAR` + `CHECK` | Avoids painful `ALTER TYPE` migrations; easy to extend |
| Email/SKU case | functional unique index `lower(...)` | Case-insensitive uniqueness without extension dependency |
| Free-form metadata | `JSONB` | Flexible audit detail, queryable if needed |

---

## 8. Seed Data (development)

Reproducible seed script creates:
- 3 roles; 3 users (one per role) with known dev-only passwords (documented, **not real secrets**).
- ~5 warehouses, ~20 products across categories, initial balances via **receipt movements** so the
  ledger reconciles from day one.
- A handful of orders in varied states (DRAFT, PLACED, RESERVED, FULFILLED, CANCELLED).
- Idempotent (safe to re-run): detects existing data and skips or uses upserts.
