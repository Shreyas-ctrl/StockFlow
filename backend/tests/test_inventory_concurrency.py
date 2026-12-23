"""Concurrency tests against real PostgreSQL.

These tests use independent database sessions in separate OS threads so that two
transactions genuinely contend for the same ``inventory_balances`` row. This is the
evidence that row locking prevents overselling -- an SQLite-only test would prove
little because SQLite serializes writes globally.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import InsufficientStockError
from app.repositories.inventory import InventoryRepository
from app.services.inventory import InventoryService, StockLine

RESULTS_OK = "ok"
RESULTS_INSUFFICIENT = "insufficient"


def _reserve_in_thread(
    session_factory: sessionmaker[Session],
    *,
    product_id: int,
    warehouse_id: int,
    quantity: int,
    barrier: threading.Barrier,
    results: list[str | None],
    index: int,
) -> None:
    with session_factory() as session:
        service = InventoryService(session)
        barrier.wait(timeout=30)
        try:
            service.reserve([StockLine(product_id, warehouse_id, quantity)])
            session.commit()
            results[index] = RESULTS_OK
        except InsufficientStockError:
            session.rollback()
            results[index] = RESULTS_INSUFFICIENT
        except Exception as exc:  # noqa: BLE001 - recorded for a clear failure message
            session.rollback()
            results[index] = f"error:{type(exc).__name__}:{exc}"


def _run_reservation_race(
    session_factory: sessionmaker[Session],
    *,
    product_id: int,
    warehouse_id: int,
    quantity: int,
    workers: int,
) -> list[str | None]:
    barrier = threading.Barrier(workers)
    results: list[str | None] = [None] * workers
    threads = [
        threading.Thread(
            target=_reserve_in_thread,
            kwargs={
                "session_factory": session_factory,
                "product_id": product_id,
                "warehouse_id": warehouse_id,
                "quantity": quantity,
                "barrier": barrier,
                "results": results,
                "index": index,
            },
        )
        for index in range(workers)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return results


def test_two_concurrent_reservations_cannot_oversell(
    session: Session,
    session_factory: sessionmaker[Session],
    make_product: Callable[..., object],
    make_warehouse: Callable[..., object],
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    InventoryService(session).receive_stock(
        product_id=product.id, warehouse_id=warehouse.id, quantity=10
    )
    session.commit()

    results = _run_reservation_race(
        session_factory,
        product_id=product.id,
        warehouse_id=warehouse.id,
        quantity=10,
        workers=2,
    )

    assert sorted(results) == [RESULTS_INSUFFICIENT, RESULTS_OK], results

    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 10
    assert balance.quantity_reserved == 10


def test_many_concurrent_reservations_never_exceed_on_hand(
    session: Session,
    session_factory: sessionmaker[Session],
    make_product: Callable[..., object],
    make_warehouse: Callable[..., object],
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    InventoryService(session).receive_stock(
        product_id=product.id, warehouse_id=warehouse.id, quantity=10
    )
    session.commit()

    workers, per_reservation = 5, 4
    results = _run_reservation_race(
        session_factory,
        product_id=product.id,
        warehouse_id=warehouse.id,
        quantity=per_reservation,
        workers=workers,
    )

    assert all(r in {RESULTS_OK, RESULTS_INSUFFICIENT} for r in results), results
    successes = results.count(RESULTS_OK)
    assert successes * per_reservation <= 10

    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_reserved == successes * per_reservation
    assert balance.quantity_reserved <= balance.quantity_on_hand

    ledger_on_hand, ledger_reserved = InventoryRepository(session).ledger_totals(
        product.id, warehouse.id
    )
    assert ledger_reserved == balance.quantity_reserved
    assert ledger_on_hand == balance.quantity_on_hand
