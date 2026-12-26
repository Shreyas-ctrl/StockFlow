# StockFlow

A production-style, multi-warehouse **inventory and order management platform**.
FastAPI + SQLAlchemy 2.x + PostgreSQL backend, React + TypeScript frontend — built as a
portfolio/interview project with an emphasis on **transactional correctness**:
row-level locking, race-condition tests, an append-only stock ledger, and a
database-enforced order state machine.

## Screenshots

![StockFlow dashboard](docs/screenshots/02-dashboard.png)

<details>
<summary>More screenshots — login, products, warehouses, inventory, movements, orders, users, order detail</summary>

| | |
|---|---|
| **Login** ![Login](docs/screenshots/01-login.png) | **Products** ![Products](docs/screenshots/03-products.png) |
| **Warehouses** ![Warehouses](docs/screenshots/04-warehouses.png) | **Inventory** ![Inventory](docs/screenshots/05-inventory.png) |
| **Movements** ![Movements](docs/screenshots/06-movements.png) | **Orders** ![Orders](docs/screenshots/07-orders.png) |
| **Users** ![Users](docs/screenshots/08-users.png) | **Order detail** ![Order detail](docs/screenshots/09-order-detail.png) |

</details>

## Feature highlights

- **Inventory that never lies**: one balances table + an append-only movement ledger;
  every change writes both in one transaction; reconciliation tests assert they agree.
- **Concurrency-safe reservations**: `SELECT … FOR UPDATE` with deterministic ordering,
  verified by real-PostgreSQL concurrency tests (no mocks — threads + real DB).
- **Order lifecycle**: `DRAFT → PLACED → RESERVED → FULFILLED` (+ `CANCELLED`), enforced
  in a service state machine and backed by DB constraints.
- **Idempotent order creation**: client `Idempotency-Key` with a DB `UNIQUE` guarantee —
  retries return the same order even under concurrent duplicates.
- **JWT auth + RBAC**: Administrator / Inventory Manager / Order Operator roles enforced
  server-side on every protected endpoint (36 API tests).
- **Uniform error envelope** `{"error": {code, message, details, request_id}}` with
  correlation IDs in logs.
- **React SPA**: dashboard (real metrics), catalogue, inventory adjustments/receipts,
  ledger, orders with lifecycle actions, admin user management (24 frontend tests).

## Quick start

Prerequisites: Docker Desktop running, Python 3.11, Node 20+.

```powershell
# 1. Database (pv volume persists between restarts)
docker compose up -d db

# 2. Backend — create venv, install, migrate, seed
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.lock.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.seed

# 3. Run the API (http://localhost:8000, docs at /docs)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload

# 4. Frontend in a second terminal
cd ..\frontend
npm install
npm run dev    # http://localhost:5173
```

Sign in with the seeded development accounts (from `app/seed.py`):

| Account | Password | Role |
|---------|----------|------|
| `admin@stockflow.dev` | `Admin@12345` | Administrator |
| `manager@stockflow.dev` | `Manager@12345` | Inventory Manager |
| `operator@stockflow.dev` | `Operator@12345` | Order Operator |

### Full stack via Docker

```powershell
docker compose --profile full up --build
# UI on http://localhost:8080 (Nginx proxies /api to the FastAPI container)
```

## Running the tests

Backend (against a disposable `stockflow_test` PostgreSQL database):

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q     # 79 tests incl. concurrency + API tests
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m scripts.benchmark   # measured numbers → docs/PERFORMANCE.md
```

Frontend:

```powershell
cd frontend
npm test        # Vitest: 24 tests
npm run build   # typecheck + production build
```

## Repository layout

```
backend/
├── app/               # FastAPI app: core, db, models, schemas, repositories, services, api
├── alembic/           # migrations
├── tests/             # pytest: correctness, concurrency, idempotency, API, authz
├── scripts/           # benchmark.py (performance measurements)
└── Dockerfile
frontend/
├── src/               # React + TS: api, auth, components, pages
└── Dockerfile         # multi-stage build → Nginx
docs/                  # requirements, architecture, DB design, ADRs, ops guide, notes
docker-compose.yml
```

## Documentation

- [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) — functional requirements + status.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — module boundaries and data flow.
- [`docs/DATABASE_DESIGN.md`](docs/DATABASE_DESIGN.md) — tables, constraints, indexes.
- [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) — endpoints, envelopes, error codes.
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — ADR log (lock ordering, savepoints, idempotency…).
- [`docs/FEATURE_STATUS.md`](docs/FEATURE_STATUS.md) — honest per-feature verification log.
- [`docs/OPERATIONS.md`](docs/OPERATIONS.md) — migrations, backup/restore, health, config.
- [`docs/LEARNING_NOTES.md`](docs/LEARNING_NOTES.md) — study notes + interview Q&A.
- [`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md) — limitations, stated plainly.

## Scope notes

Deliberately **out of scope**: payments, multi-currency/FX, background job queues, Redis,
microservices, Kubernetes. See `docs/IMPLEMENTATION_PLAN.md` for the phased plan and the
trade-offs behind these choices.
