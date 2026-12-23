# StockFlow — Operations Guide

How to run, migrate, back up, and observe the platform locally. Everything here has been
executed on this machine; commands are recorded verbatim.

---

## 1. Environment

| Component | Value |
|-----------|-------|
| Backend | FastAPI + SQLAlchemy 2.x, Python 3.11 (`backend/.venv`) |
| Database | PostgreSQL running via Docker Compose (`docker-compose.yml`, service `db`) |
| Image | `postgres:15` locally (see ADR-0009; compose defaults to 16 via `POSTGRES_IMAGE`) |
| Databases | `stockflow` (dev), `stockflow_test` (test) |
| Frontend | Vite dev server on `http://localhost:5173` |
| API | `http://localhost:8000`, OpenAPI docs at `/docs` |

Start everything:

```powershell
docker compose up -d db            # database
.\.venv\Scripts\alembic.exe upgrade head   # from backend/
.\.venv\Scripts\python.exe -m app.seed     # idempotent demo data
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload   # API (backend/)
cd ..\frontend; npm run dev        # UI
```

---

## 2. Migrations

Schema lives in `backend/alembic/versions/` and is applied by Alembic. The models define
the schema; Alembic moves the database between versions.

```powershell
# from backend/
alembic upgrade head                        # apply all pending migrations
alembic downgrade -1                        # undo the last migration
alembic current                             # show applied revision
alembic revision --autogenerate -m "change"  # draft a new migration from model diffs
```

**Rules followed in this repo:**

1. Every schema change is a reviewed migration file, never `Base.metadata.create_all`
   (the *test* harness is the exception: it boots from migrations to prove they are
   sufficient — see `tests/conftest.py`).
2. Drift check: after `upgrade head`, `alembic revision --autogenerate -m "drift check"`
   must produce an **empty** revision. This was verified twice (initial schema).
3. Migration files are additive per release; destructive changes (drops, type rewrites)
   are done in two migrations to keep old code deployable (the standard
   *expand → contract* pattern).

**First deployment:** `alembic upgrade head` creates all 12 tables, indexes,
`CHECK`/`UNIQUE` constraints, and the functional indexes on `lower(email)`/`lower(sku)`.

---

## 3. Backup and restore

The single source of truth is PostgreSQL. Back up with `pg_dump` (logical, restores to
any minor version of 15/16):

```powershell
# Inside Docker (host shell)
docker exec -t stockflow-db pg_dump -U stockflow -Fc stockflow > backup_stockflow.dump

# Restore into an empty database
docker exec -i stockflow-db pg_restore -U stockflow -d stockflow --clean --if-exists < backup_stockflow.dump
```

Notes:

- `-Fc` custom format is compressed and allows selective restore
  (`pg_restore --table=inventory_movements`).
- Physical backups (`pg_basebackup`) only make sense with WAL archiving — out of scope
  for a local, single-node deployment, documented as an operational limitation.
- Restore drills: a verification restore runs `alembic current` afterwards; if it prints
  the head revision and `SELECT count(*) FROM inventory_movements` matches the last known
  ledger length, the backup is usable.

**Test database is disposable:** recreate with
`alembic upgrade head` against `TEST_DATABASE_URL`; never restore dev data into it.

---

## 4. Health probes

| Endpoint | Purpose | Dependency |
|----------|---------|------------|
| `GET /health` | Liveness — process is up | none |
| `GET /health/ready` | Readiness — DB reachable (runs `SELECT 1`) | database |

Probe semantics:

- Liveness failing → restart the process.
- Readiness failing → remove the instance from load balancers, do not restart.

## 5. Logs and correlation IDs

- Logs are JSON lines (stdlib `logging`) with `event`, `request_id`, `user_id` where
  applicable (`app/core/logging.py`).
- `RequestContextMiddleware` (`app/api/middleware.py`) accepts an inbound
  `X-Request-ID` or generates one, exposes it on the response and error envelope, and
  binds it for the whole request via `ContextVar`.
- To trace a failure: take the `request_id` from the client-visible error response and
  grep the service logs for it — every line for that request shares it.

## 6. Configuration

All configuration is typed via `pydantic-settings` (`app/core/config.py`), sourced from
the environment and an optional git-ignored `.env`.

| Variable | Default | Purpose |
|----------|---------|---------|
| `ENVIRONMENT` | `development` | Behaviour/secret validation gate |
| `LOG_LEVEL` | `INFO` | JSON log verbosity |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allow-list |
| `DATABASE_URL` | local dev DSN | Dev database |
| `TEST_DATABASE_URL` | local test DSN | Test database (`pytest`) |
| `SECRET_KEY` | dev-only value | JWT signing; **must** be replaced in production |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | JWT lifetime |

Guards that run at startup (fail fast):

- `SECRET_KEY` still equal to the dev default while `ENVIRONMENT=production` → refuse
  to start (see `_no_default_secret_in_production`).
- Unknown env keys are ignored (`extra="ignore"`) rather than crashing.

## 7. Rate limiting — decision record

**Not implemented.** Justification:

- The threat profile is an internal/operational B2B UI, not a public API.
- Token auth already gates every mutating endpoint; there is no anonymous write surface
  except `POST /auth/login` (susceptible to credential stuffing for a probe per
  IP — mitigated by Argon2's cost, short tokens, and the fact that real deployments
  terminate TLS/proxy where rate limiting belongs, e.g. `limit_req` in Nginx).
- If it becomes justified, implement in a middleware/banner layer (429 + envelope), not
  in domain services, so the transaction semantics stay clean.

## 8. Local troubleshooting

| Symptom | Cause / fix |
|---------|-------------|
| `psycopg` connection timeouts | Docker Desktop has stopped; start it, `docker compose up -d db`, re-run |
| `docker inspect stockflow-db` unhealthy | `docker logs stockflow-db`; usually first-boot init still running |
| Frontend can't reach API | API not on `:8000`, or `VITE_API_BASE_URL` wrong; check browser console + CORS allow-list |
| `alembic` offline | run from `backend/` with the venv activated (`.venv\Scripts\Activate.ps1`) |
| Login fails with 401 | seed not applied — run `python -m app.seed` (accounts in `app/seed.py`) |
