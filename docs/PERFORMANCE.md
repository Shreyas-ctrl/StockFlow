# StockFlow — Performance Measurements

All numbers below were **actually measured** by `backend/scripts/benchmark.py` on this
machine against the real (`stockflow_test`) PostgreSQL database. Re-run it yourself:

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.benchmark
```

## Environment (as measured)

| Item | Value |
|------|-------|
| Date | 2026-10-18 |
| Python | 3.11.5 |
| OS | Windows-10-10.0.26300-SP0 (bare metal laptop, not virtualised) |
| CPUs | 16 logical |
| Database | PostgreSQL 15.18 via Docker Desktop (Linux engine, WSL2) |
| Driver | SQLAlchemy 2.1.5 + psycopg 3.3.6 (transactional sessions, pool_size default) |

## Method

- Threads spawn independent SQLAlchemy sessions (separate PostgreSQL sessions) in one
  process; correctness is verified **out of the database**, not asserted in Python.
- Latencies are per-operation wall-clock milliseconds collected in-process.
- The benchmark script is the definitive source; this doc records one run verbatim.

## Results

### 1. Single-writer receipts (hot write path)

400 sequential `receive_stock` operations (INSERT ledger row + balance update) in **one
session/transaction each**, committed serially.

| Metric | Value |
|--------|-------|
| Total time | 5.533 s |
| Throughput | **72.3 ops/s** |
| Latency p50 | 14.54 ms |
| Latency p95 | 22.03 ms |

### 2. Contended reservations (one hot SKU row)

25 threads × 4 attempts race to reserve 10 units each from a **single pool of 100 units**
(one `inventory_balances` row, `SELECT … FOR UPDATE` serialized). 90 of the 100 attempts
are expected to fail on purpose.

| Metric | Value |
|--------|-------|
| Total attempts / successes | 100 / **10** (exactly = 100 stock ÷ 10 qty — **no overselling**) |
| Total time | 0.884 s |
| Attempts/s | 113.1 |
| Latency p50 (per attempt, success or failure) | 116.75 ms |
| Latency p95 (per attempt) | 626.72 ms |

## Interpretation (why these numbers, honestly)

- **Single-writer receipts at ~72 ops/s** are dominated by per-transaction commit fsync on
  WSL2 Docker storage — the app does multiple statements per op (upsert ensure-row, row
  lock, balance update, ledger insert, audit insert). This is the durability cost of an
  append-only ledger and is *not* a PostgreSQL ceiling.
- **Contention cost is visible and bounded:** under 25-way contention on one row, the
  median op waits ~117 ms and the p95 ~0.63 s because every writer queues behind
  `FOR UPDATE`. Throughput on the **hot** row is therefore bounded (~113 attempts/s incl.
  failures); the winners are those who get the lock before the pool runs out. This is the
  deliberate trade-off of ADR-0008 (correctness > throughput on one row).
- **What this does NOT claim:** no multi-machine, no HTTP-end-to-end, no production
  tuning (fsync/wal settings, pgbouncer pooling, partitioned ledger) is measured. Numbers
  are one local run; expect different absolute values elsewhere — re-run the script.
