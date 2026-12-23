# StockFlow — Implementation Plan

> Status: **Phases 0–9 complete.** Backend 79/79 tests on real PostgreSQL, frontend
> 24/24 tests, typecheck/lint/build clean; performance measured (`docs/PERFORMANCE.md`).
> Container builds blocked by environment (Docker Hub CDN EOF) — see ADR-0016.
> See `docs/FEATURE_STATUS.md` for the verified feature list.

StockFlow is a production-style, multi-warehouse **inventory and order management platform**
built as a portfolio and interview-preparation project. It is a modular monolith, not a
tutorial CRUD app and not a microservices demo.

---

## 1. Environment Inspection (Phase 0 results)

Inspected on: Windows (win32), `C:\Users\Shreyas Bibhuty\Desktop\Projects\Stockflow`.

| Item | Finding | Impact |
|------|---------|--------|
| Working directory | **Empty** (0 entries) | Clean slate; nothing to overwrite/delete |
| Git repo | Not a repository | `git init` needed (will confirm before running) |
| Python | 3.11.5 | Backend runtime |
| pip | 23.2.1 | Dependency management |
| `venv` | Available | Isolated backend environment |
| Node.js | v25.6.1 | Frontend toolchain |
| npm | 11.9.0 | Frontend dependency management |
| Docker CLI | 29.6.1 | Container runtime |
| Docker Compose | v5.3.0 | Local orchestration |
| Docker daemon | **NOT running** (Docker Desktop Linux engine unreachable) | User must start Docker Desktop before Phase 2 DB / Phase 8 verification |
| PostgreSQL local | Not installed, no `psql`, no service | PostgreSQL will run as a container |

**No existing work is at risk.** Nothing will be deleted or overwritten.

### Environment limitations to be honest about
- Docker daemon down at inspection time → PostgreSQL-backed tests cannot run until it is started.
- Native (non-container) PostgreSQL is unavailable, so **all DB work depends on Docker Compose**.
- Frontend will run on the host (Vite dev server) during development; a production build will be
  served via Nginx (container) in the full Compose profile.

---

## 2. Why This Project (scope discipline)

Demonstrates the skills an entry-level Software Engineer is expected to own:

- Object-oriented / layered design and clear module boundaries
- REST API design and backend architecture
- Relational modelling, SQL, constraints and indexes
- **Transactions and concurrency control** (the differentiator of this project)
- Validation, error handling, authn/authz
- Automated testing incl. **real PostgreSQL concurrency tests**
- Logging, observability, health checks
- Docker + reproducible deployment
- Honest technical documentation

**Explicitly out of scope:** real payment processing, Kafka/Kubernetes/Elasticsearch/
microservices, fake analytics, invented benchmarks.

---

## 3. Proposed Technology Stack

Versions are **proposals**; exact pins will be fixed and recorded in Phase 2 by resolving
compatible releases (`pip freeze` / `package-lock.json`). Any deviation will be documented in
`docs/DECISIONS.md`.

### Backend
| Concern | Choice | Notes |
|---------|--------|-------|
| Language | Python 3.11 | Installed |
| Web framework | FastAPI | Async ASGI, OpenAPI by default |
| Validation | Pydantic v2 + pydantic-settings | Request/response + config |
| ORM | SQLAlchemy 2.x (typed, `Mapped[]`) | Modern 2.0 style |
| Driver | psycopg 3 | Modern PG driver |
| Migrations | Alembic | Versioned schema |
| Database | PostgreSQL 16 (container) | Source of truth |
| Auth | PyJWT (HS256) + Argon2 password hashing | Access tokens |
| Testing | pytest, pytest-asyncio, httpx | Real test DB |
| Logging | stdlib `logging` + JSON formatter + correlation-id middleware | No heavy dep |

### Frontend
| Concern | Choice |
|---------|--------|
| Framework | React + TypeScript |
| Build | Vite |
| Routing | react-router |
| Server state | TanStack Query (loading/error/empty states) |
| Tests | Vitest + React Testing Library |

### Infrastructure
Docker, Docker Compose, `.env`-based config, `.env.example` (no secrets committed).

**Redis: intentionally omitted initially.** There is no requirement (no caching need or
background-job coordination) that justifies it. It will only be added if a concrete need
appears, and never as the source of truth for stock or orders.

---

## 4. Proposed Repository Structure

```
Stockflow/
├── backend/
│   ├── app/
│   │   ├── main.py                 # App factory, router wiring, middleware
│   │   ├── core/                   # config, security, logging, exceptions
│   │   ├── db/                     # engine, session, base, seed
│   │   ├── models/                 # SQLAlchemy ORM models
│   │   ├── schemas/                # Pydantic request/response models
│   │   ├── repositories/           # Data-access layer
│   │   ├── services/               # Business logic (inventory, orders, auth)
│   │   ├── api/v1/                 # Routers (thin, delegate to services)
│   │   └── dependencies/           # Auth/RBAC/pagination dependencies
│   ├── alembic/                    # Migrations
│   ├── tests/                      # unit + integration + concurrency
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/ (api, components, pages, hooks, context, types)
│   ├── package.json
│   └── Dockerfile
├── docs/                           # this documentation set
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## 5. Phased Delivery & Exit Criteria

Each phase ends with: tests run, `FEATURE_STATUS.md` + `LEARNING_NOTES.md` updated,
and **explicit approval requested before the next phase**.

| Phase | Deliverable | Exit criteria |
|-------|-------------|---------------|
| **0** | Inspection, plan, feature checklist | This doc + `FEATURE_STATUS.md` |
| **1** | Requirements, architecture, DB design, API contract | Design docs reviewed & approved |
| **2** | Schema, migrations, constraints, repositories, seed | Migrations apply cleanly; inventory correctness tests pass on PostgreSQL |
| **3** | Order engine + state machine + idempotency | State-transition, reservation, oversell and rollback tests pass |
| **4** | REST API + JWT auth + RBAC | Endpoint, validation, authz tests pass |
| **5** | React/TS frontend | Pages functional against real API; loading/empty/error states |
| **6** | Full automated test suite | Concurrency tests on real PostgreSQL pass |
| **7** | Logging, correlation IDs, health/readiness, config validation | Documented + verified |
| **8** | Dockerfiles, Compose, docs, clean-setup verification | Reproducible from clean checkout |
| **9** | Query/index review, measured performance, trade-offs | Measured results with documented method |

If time is constrained, priority is a **fully working, tested, documented core** over
half-finished advanced features.

---

## 6. Assumptions, Dependencies, Risks, Trade-offs

### Assumptions
- Single-machine local development; Docker Desktop can be started.
- English locale, single currency (stored as numeric, no FX).
- One physical fulfillment location per order line; no split shipments in v1.
- No external identity provider; local users with hashed passwords.

### Dependencies
- Docker daemon (blocking for DB work).
- Stable, compatible dependency versions (pinned in Phase 2).

### Risks
| Risk | Mitigation |
|------|-----------|
| Docker daemon unavailable | User starts Docker Desktop; document requirement clearly |
| Native PG ENUM migration pain | Use `VARCHAR` + `CHECK` constraints (documented in DECISIONS) |
| Concurrency bugs (oversell, negative stock) | Row-level locks + CHECK constraints + concurrency tests on PG |
| Deadlocks with multi-line orders | Deterministic lock ordering (sort by product, warehouse) |
| Scope creep | Phased gates; Redis/microservices excluded without demonstrated need |
| bcrypt/passlib version breakage | Use Argon2 hashing via a maintained library; pin versions |

### Key trade-offs (details in `docs/DECISIONS.md` when implemented)
- `SELECT ... FOR UPDATE` row locks vs. atomic conditional `UPDATE` (clarity+snapshot vs.
  throughput) — chosen: `FOR UPDATE` for the read-validate-ledger pattern, documented limits.
- Per-line warehouse vs. order-level warehouse — chosen: per-line (multi-warehouse flexibility).
- `roles` + `user_roles` tables vs. single role column — chosen: tables (extensible, demonstrates M2M).
- JWT access tokens vs. server sessions — chosen: stateless JWT (simple, API-friendly), with
  documented revocation limitation.

---

## 7. Approval Gates

Before coding begins, the following must be approved:
1. This implementation plan.
2. The Phase 1 design set:
   `docs/REQUIREMENTS.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE_DESIGN.md`,
   `docs/API_CONTRACT.md`.
3. The proposed technology stack and pinned-version strategy.
4. Running `git init` (no commits without explicit request).
