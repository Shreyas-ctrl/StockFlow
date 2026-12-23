# StockFlow — Requirements

> Phase 1 design document. **Proposal — pending approval.**
> Functional and non-functional requirements for a multi-warehouse inventory and order
> management platform for a fictional small distributor.

---

## 1. Problem Statement

A small distributor holds stock across multiple warehouses, sells to customers, and fulfils
orders from those warehouses. Today this is tracked in spreadsheets, causing:

- Overselling (two operators commit the same stock).
- Negative or phantom balances that don't reconcile with physical counts.
- No audit trail of who changed what and why.
- No clear order lifecycle or role separation.

StockFlow provides a **single relational source of truth** for products, warehouses, stock
balances, an immutable movement ledger, and customer orders with a controlled lifecycle.

---

## 2. Actors / Personas

| Actor | Description | Primary actions |
|-------|-------------|-----------------|
| **Administrator** | Manages the platform | Manage users/roles, all inventory actions, view everything |
| **Inventory Manager** | Owns stock accuracy | Receive stock, adjust stock, view balances/ledger, manage products & warehouses |
| **Order Operator** | Handles customer orders | Create/place/cancel/fulfil orders, view products & availability |

All actors authenticate. Authorization is **enforced on the backend** (frontend is convenience only).

---

## 3. Functional Requirements

### 3.1 Identity & Access
- **FR-A1** Users authenticate with email + password; passwords hashed with Argon2.
- **FR-A2** Successful login returns a signed access token (JWT).
- **FR-A3** An authenticated user can retrieve their own profile and roles.
- **FR-A4** An Administrator can list users and change a user's roles and active status.
- **FR-A5** Requests are authorized by role; unauthorized actions return `403`, unauthenticated return `401`.
- **FR-A6** A user cannot deactivate themselves (guards against lockout).

### 3.2 Products
- **FR-P1** Create/list/retrieve/update products.
- **FR-P2** SKU is unique (case-insensitive) and required.
- **FR-P3** Products have a name, optional description, unit price, unit of measure, and a
  `low_stock_threshold` used by the dashboard.
- **FR-P4** Products are deactivated (soft delete) rather than hard-deleted when referenced by history.
- **FR-P5** Listing supports pagination, search (name/SKU), and sorting.

### 3.3 Warehouses
- **FR-W1** Create/list/retrieve/update warehouses.
- **FR-W2** Warehouse `code` is unique.
- **FR-W3** Warehouses can be deactivated.

### 3.4 Inventory
- **FR-I1** Maintain a balance per (product, warehouse): `on_hand` and `reserved`.
- **FR-I2** Record a **receipt** (increase `on_hand`).
- **FR-I3** Record an **adjustment** (increase or decrease `on_hand`) with a mandatory reason.
- **FR-I4** Reserve stock for an order (`reserved` increases; `on_hand` unchanged).
- **FR-I5** Release a reservation (`reserved` decreases).
- **FR-I6** Fulfil a reservation (`reserved` decreases **and** `on_hand` decreases).
- **FR-I7** Every operation above writes an **immutable ledger entry** in the same transaction.
- **FR-I8** `on_hand` and `reserved` may never be negative; `reserved <= on_hand`.
- **FR-I9** Query balances (by product/warehouse) and the movement ledger (paginated, filtered).
- **FR-I10** Available-to-promise = `on_hand - reserved`.

### 3.5 Orders
- **FR-O1** Create a draft order with customer info and one or more line items
  (product + warehouse + quantity + optional unit price snapshot).
- **FR-O2** An order follows a strict state machine (see §5) and rejects invalid transitions.
- **FR-O3** Placing an order moves `DRAFT → PLACED`.
- **FR-O4** Reserving moves `PLACED → RESERVED`, atomically reserving **all** lines, or none.
- **FR-O5** Cancelling (from `DRAFT`, `PLACED`, or `RESERVED`) moves to `CANCELLED` and releases any held stock.
- **FR-O6** Fulfilling (`RESERVED → FULFILLED`) converts reserved stock into shipped stock.
- **FR-O7** An order cannot be fulfilled twice.
- **FR-O8** Every transition appends an `order_status_history` row.
- **FR-O9** Order placement accepts an **idempotency key**; repeating the same request returns the
  same order instead of creating a duplicate (enforced by a DB unique constraint).
- **FR-O10** Lists support pagination, filter by status/customer, and sorting.

### 3.6 Audit & Dashboard
- **FR-D1** Security-relevant and state-changing actions append an `audit_events` row.
- **FR-D2** Dashboard summary returns **real** data: active product count, stock per warehouse,
  low-stock products, pending (non-terminal) orders, and recent movements.
- **FR-D3** Health endpoint (liveness) and readiness endpoint (checks DB connectivity).

---

## 4. Non-Functional Requirements

| ID | Category | Requirement |
|----|----------|-------------|
| NFR-1 | Consistency | Inventory balance and ledger are always consistent; all changes atomic |
| NFR-2 | Concurrency | No overselling / negative stock under concurrent requests (PostgreSQL row locking) |
| NFR-3 | Integrity | DB enforces FKs, CHECK, UNIQUE, NOT NULL — not only application code |
| NFR-4 | Security | Argon2 hashing, JWT auth, RBAC, no committed secrets, parameterized SQL |
| NFR-5 | API | Versioned `/api/v1`, typed schemas, consistent errors, OpenAPI docs |
| NFR-6 | Validation | Friendly, field-level validation messages; reject malformed/negative quantities |
| NFR-7 | Observability | Structured JSON logs, request/correlation IDs, health/readiness |
| NFR-8 | Testing | Unit + integration + real-PostgreSQL concurrency tests; reproducible |
| NFR-9 | Portability | Runs via Docker Compose from a clean checkout |
| NFR-10 | Maintainability | Layered modules, type hints, small files, logic in services |
| NFR-11 | Performance | Paginated endpoints; indexes on real access patterns; no N+1 queries |
| NFR-12 | Documentation | Honest docs: architecture, DB, API, decisions, limitations |

### Performance targets (to be **measured**, not assumed)
- Balance and order list endpoints return within a reasonable budget on a modest dataset
  (target: p95 < 200 ms for single-page reads on seed data).
- Actual numbers will be recorded in Phase 9 with hardware, dataset size, and command used.

---

## 5. Lifecycles

### 5.1 Inventory lifecycle
```
None ──receipt────────────────▶ on_hand ↑            (ledger: RECEIPT)
None ──adjustment(+/-)────────▶ on_hand ±           (ledger: ADJUSTMENT)
on_hand ──reserve──▶ reserved ↑ (on_hand same)      (ledger: RESERVATION)
reserved ──release─▶ reserved ↓ (on_hand same)      (ledger: RELEASE)
reserved ──fulfill─▶ on_hand ↓ & reserved ↓         (ledger: FULFILLMENT)
```

### 5.2 Order state machine
```
              place                 reserve                 fulfill
  DRAFT ─────────────▶ PLACED ─────────────▶ RESERVED ─────────────▶ FULFILLED (terminal)
    │                     │                       │
    │ cancel              │ cancel                │ cancel
    ▼                     ▼                       ▼
 CANCELLED (terminal)  CANCELLED            CANCELLED (releases stock)
```
- `PLACED → RESERVED` may fail (insufficient stock). The reserve transaction rolls back
  completely; the order **remains `PLACED`** and a `RESERVATION_FAILED` history entry is
  recorded with a reason. The caller may retry or cancel.
- `FULFILLED`, `CANCELLED` are terminal.

---

## 6. Release Scoping

### Essential (v1 / first release)
Auth + RBAC; products; warehouses; balances; receipts & adjustments; ledger; orders + full
lifecycle; idempotent placement; audit events; dashboard; health; tests incl. concurrency;
Docker Compose; core docs.

### Optional extensions (only if core is complete and justified)
- Reservation expiry / auto-release.
- Returns / stock transfers between warehouses.
- Purchase orders and suppliers.
- CSV import/export.
- Rate limiting and Redis caching (only with measured need).

---

## 7. Assumptions & Open Questions

**Assumptions**
1. Single currency; prices stored as `NUMERIC`, no FX.
2. One warehouse per order line; multi-warehouse orders are allowed across lines.
3. No partial fulfilment in v1 (an order is fulfilled in full).
4. Physical stock counts are represented by adjustments, not a separate count module.

**Open questions for approval**
- Q1: Separate explicit `reserve` endpoint, or auto-reserve as part of `place`? (Proposed: `place`
  attempts reservation, with a separate retry endpoint — see ARCHITECTURE §6.)
- Q2: Should users have multiple roles or exactly one? (Proposed: many-to-many, seeded with the three.)
- Q3: Is soft-delete via `is_active` acceptable for products/warehouses? (Proposed: yes.)
