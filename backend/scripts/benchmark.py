"""Performance benchmarks for StockFlow (real PostgreSQL, no mocks).

Measures, on the disposable test database:

1. Single-writer throughput for stock receipts (the hot write path).
2. Contended reservation throughput: many threads fight over one hot SKU with a
   limited stock pool; verifies the invariant (successful reservations == sellable
   stock) and reports wall time and latency percentiles.

Method notes (also printed in the output):
- Threads run against independent SQLAlchemy sessions (separate TCP sessions).

Run from backend/ with the venv active:
    python -m scripts.benchmark
"""

from __future__ import annotations

import os
import platform
import statistics
import sys
import threading
import time
from decimal import Decimal

sys.path.insert(0, ".")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import make_engine  # noqa: E402
from app.models.catalog import Product, Warehouse  # noqa: E402
from app.models.inventory import InventoryBalance, InventoryMovement  # noqa: E402
from app.services.inventory import InventoryService, StockLine  # noqa: E402

RECEIPT_OPS = 400
CONTENTION_THREADS = 25
CONTENTION_PER_THREAD = 4
CONTENTION_STOCK = 100  # total sellable units on the hot SKU
CONTENTION_QTY = 10  # units requested per attempt (-> exactly 10 can succeed)


def make_session_factory() -> sessionmaker[Session]:
    settings = get_settings()
    engine = make_engine(settings.test_database_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


def reset_tables(factory: sessionmaker[Session]) -> None:
    with factory() as session:
        session.execute(
            text(
                "TRUNCATE user_roles, users, roles, order_status_history, "
                "stock_reservations, order_items, orders, inventory_movements, "
                "inventory_balances, products, warehouses, audit_events "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()


def seed_factory_data(factory: sessionmaker[Session], products: int, warehouses: int) -> None:
    with factory() as session:
        for p in range(products):
            session.add(
                Product(
                    sku=f"BENCH-SKU-{p}",
                    name=f"Bench product {p}",
                    unit_price=Decimal("10.00"),
                )
            )
        for w in range(warehouses):
            session.add(Warehouse(code=f"BW{w}", name=f"Bench warehouse {w}"))
        session.commit()


def stock_up(
    service: InventoryService,
    product_ids: list[int],
    warehouse_ids: list[int],
    per_balance: int,
) -> None:
    for pid in product_ids:
        for wid in warehouse_ids:
            service.receive_stock(
                product_id=pid, warehouse_id=wid, quantity=per_balance
            )
    service.session.commit()


def benchmark_single_writer(factory: sessionmaker[Session]) -> dict[str, object]:
    """Serial receipts against one balance row: raw single-session write throughput."""
    with factory() as session:
        product = session.query(Product).order_by(Product.id).first()
        warehouse = session.query(Warehouse).order_by(Warehouse.id).first()
        service = InventoryService(session)

        latencies: list[float] = []
        started = time.perf_counter()
        for _ in range(RECEIPT_OPS):
            op_started = time.perf_counter()
            service.receive_stock(
                product_id=product.id, warehouse_id=warehouse.id, quantity=100
            )
            session.commit()
            latencies.append((time.perf_counter() - op_started) * 1000)
        elapsed = time.perf_counter() - started

    return {
        "name": "single-writer receipts",
        "operations": RECEIPT_OPS,
        "elapsed_seconds": round(elapsed, 3),
        "ops_per_second": round(RECEIPT_OPS / elapsed, 1),
        "latency_ms_p50": round(statistics.median(latencies), 2),
        "latency_ms_p95": round(percentile(latencies, 95), 2),
    }


def benchmark_contended_reservations(
    factory: sessionmaker[Session],
) -> dict[str, object]:
    """N threads race to reserve from one limited stock pool on a single row."""
    # fresh balance with CONTENTION_STOCK units
    with factory() as session:
        product = session.query(Product).order_by(Product.id).first()
        warehouse = session.query(Warehouse).order_by(Warehouse.id).first()
        balance = (
            session.query(InventoryBalance)
            .filter_by(product_id=product.id, warehouse_id=warehouse.id)
            .one()
        )
        balance.quantity_on_hand = CONTENTION_STOCK
        balance.quantity_reserved = 0
        session.query(InventoryMovement).delete()
        session.commit()

    total_attempts = CONTENTION_THREADS * CONTENTION_PER_THREAD
    latencies: list[float] = []
    latencies_lock = threading.Lock()
    successes = []
    barrier = threading.Barrier(CONTENTION_THREADS)

    def worker(worker_index: int) -> None:
        SessionLocal = factory
        session = SessionLocal()
        service = InventoryService(session)
        local_successes = 0
        try:
            barrier.wait()
            for _ in range(CONTENTION_PER_THREAD):
                op_started = time.perf_counter()
                try:
                    service.reserve(
                        lines=[
                            StockLine(
                                product_id=product.id,
                                warehouse_id=warehouse.id,
                                quantity=CONTENTION_QTY,
                            )
                        ]
                    )
                    session.commit()
                    local_successes += 1
                except Exception:
                    session.rollback()
                finally:
                    with latencies_lock:
                        latencies.append((time.perf_counter() - op_started) * 1000)
        finally:
            successes.append(local_successes)
            session.close()

    started = time.perf_counter()
    threads = [
        threading.Thread(target=worker, args=(i,)) for i in range(CONTENTION_THREADS)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed = time.perf_counter() - started

    total_successes = sum(successes)
    # Invariant: we could never oversell the pool.
    assert CONTENTION_STOCK % CONTENTION_QTY == 0, "pool must divide evenly"
    expected = CONTENTION_STOCK // CONTENTION_QTY
    assert total_successes == expected, (
        f"invariant violated: {total_successes} successes, expected {expected}"
    )

    return {
        "name": "contended reservations (single hot SKU row)",
        "threads": CONTENTION_THREADS,
        "attempts": total_attempts,
        "successful_reservations": total_successes,
        "expected_reservations": expected,
        "elapsed_seconds": round(elapsed, 3),
        "attempts_per_second": round(total_attempts / elapsed, 1),
        "latency_ms_p50": round(statistics.median(latencies), 2),
        "latency_ms_p95": round(percentile(latencies, 95), 2),
    }


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(int(len(ordered) * pct / 100), len(ordered) - 1)
    return ordered[index]


def environment_info() -> dict[str, str]:
    settings = get_settings()
    with make_engine(settings.test_database_url).connect() as conn:
        version = conn.execute(text("select version()")).scalar_one()
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpus": str(os.cpu_count()),
        "postgres": version.split(" on")[0].strip(),
    }


def main() -> None:
    factory = make_session_factory()
    reset_tables(factory)
    seed_factory_data(factory, products=3, warehouses=2)

    with factory() as session:
        product_ids = [row[0] for row in session.query(Product.id).all()]
        warehouse_ids = [row[0] for row in session.query(Warehouse.id).all()]
    service = InventoryService(factory())
    stock_up(service, product_ids, warehouse_ids, per_balance=2000)

    results: list[dict[str, object]] = [
        benchmark_single_writer(factory),
        benchmark_contended_reservations(factory),
    ]

    import json

    output = {
        "environment": environment_info(),
        "method": "threads + independent SQLAlchemy sessions in one process; real DB",
        "benchmarks": results,
    }
    print(json.dumps(output, indent=2, default=str))


if __name__ == "__main__":
    main()
