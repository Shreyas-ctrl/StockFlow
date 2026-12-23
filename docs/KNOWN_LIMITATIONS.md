# StockFlow — Known Limitations

Honest, current limitations. Nothing here is hidden from a reviewer.

## Environment-forced
1. **PostgreSQL 15, not 16.** The registry CDN failed while pulling `postgres:16` in this
   environment, so local development uses `postgres:15` via `POSTGRES_IMAGE`. Code uses only
   features common to both. See DECISIONS ADR-0009.
2. **Docker image builds cannot run in this environment.** Every Docker Hub blob download
   (`python`, `node`, `nginx`, …) fails with `EOF` from the CDN, so the backend/frontend
   Dockerfiles could not be *built* here (see ADR-0016). `docker compose config` and the
   host-side equivalents of every in-image step were verified instead.
3. **Docker daemon must be running.** No native PostgreSQL is installed; all database work is
   containerised. Docker Desktop must be started before running migrations/tests.

## By design / scope
3. **No partial fulfilment.** An order is fulfilled in full; there is no per-line shipment.
4. **No reservation expiry.** A reserved order holds stock until it is cancelled or fulfilled.
   A real system would add a TTL and a background sweeper.
5. **Idempotency keys are never pruned.** `orders.idempotency_key` is unique but not expired;
   a cleanup job is a future improvement.
6. **Single currency, no FX.** Prices are stored and compared as plain decimals.
7. **No payments.** Intentionally out of scope — this is an inventory/order platform.

## Correctness / concurrency
8. **Per-row write serialization.** `FOR UPDATE` serializes writers on a hot
   (product, warehouse) row. Under very high contention this forms a queue; the alternative
   (lock-free conditional updates, or partitioning hot SKUs) is documented but not implemented.
9. **`READ COMMITTED`, not `SERIALIZABLE`.** Correctness relies on explicit row locks; a
   future change that reads without locking could reintroduce races. This contract is enforced
   by keeping all stock mutation inside `InventoryService`.
10. **Ledger snapshot columns** (`on_hand_after`, `reserved_after`) are only meaningful because
    they are written while the balance row is locked. Reading them outside that guarantee is
    still fine (they are historical), but they are not a substitute for the balance row.

## Security
11. **JWT revocation is not implemented.** Access tokens are valid until expiry; there is no
    deny-list. Short expiry limits the window. There are also no refresh tokens — the client
    re-authenticates when the access token expires.
12. **Email validation is regex-based**, not full RFC 5322 (avoids the `email-validator`
    dependency). See DECISIONS ADR-0013.
13. **No rate limiting yet.** Planned for Phase 7 only if justified.
14. **TLS is not terminated by the app.** A real deployment must terminate TLS at the proxy.
15. **CORS is permissive in development.** Origins come from configuration; production must set
    an explicit allow-list.

## Testing
16. **Performance numbers are local and un-tuned.** Real measurements exist
    (`docs/PERFORMANCE.md`, `backend/scripts/benchmark.py`), but they are single-machine
    runs: no production tuning (fsync/WAL/pool sizing), no multi-node or HTTP e2e load
    profile. Re-run the benchmark for your hardware rather than trusting absolutes.
17. **Frontend verified via Vitest, not browser e2e.** 24 Vitest + React Testing Library
    tests cover the API client, auth context and shared components; no Playwright/Cypress
    e2e suite exists, so full-browser flows are not automatically verified.
18. **Concurrency tests use threads, not separate processes/hosts.** They demonstrate real
    PostgreSQL row-lock behaviour from independent sessions, which is the relevant guarantee;
    they are not a distributed load test.

## Operational
19. **No automated backup schedule.** Migration and backup/restore *procedures* will be
    documented in Phase 7; nothing here runs backups automatically.
20. **No cloud deployment.** Any deployment is documented, not claimed as live.
