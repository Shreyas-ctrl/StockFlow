"""Order-level concurrency: oversell prevention and double-fulfilment prevention."""

from __future__ import annotations

import threading
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import InvalidStateTransitionError
from app.repositories.inventory import InventoryRepository
from app.services.inventory import InventoryService
from app.services.orders import OrderItemInput, OrderService

OK = "ok"
INVALID = "invalid"
RESERVED = "reserved"
PLACED = "placed"


def _place_in_thread(
    session_factory: sessionmaker[Session],
    *,
    order_id: int,
    barrier: threading.Barrier,
    results: list[str | None],
    index: int,
) -> None:
    with session_factory() as session:
        service = OrderService(session)
        barrier.wait(timeout=30)
        try:
            result = service.place_order(order_id)
            session.commit()
            results[index] = PLACED if result.reservation_failed else RESERVED
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results[index] = f"error:{type(exc).__name__}:{exc}"


def _fulfill_in_thread(
    session_factory: sessionmaker[Session],
    *,
    order_id: int,
    barrier: threading.Barrier,
    results: list[str | None],
    index: int,
) -> None:
    with session_factory() as session:
        service = OrderService(session)
        barrier.wait(timeout=30)
        try:
            service.fulfill_order(order_id)
            session.commit()
            results[index] = OK
        except InvalidStateTransitionError:
            session.rollback()
            results[index] = INVALID
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results[index] = f"error:{type(exc).__name__}:{exc}"


def _run(target, session_factory, order_ids, workers):  # noqa: ANN001
    barrier = threading.Barrier(workers)
    results: list[str | None] = [None] * workers
    threads = [
        threading.Thread(
            target=target,
            kwargs={
                "session_factory": session_factory,
                "order_id": order_ids[index],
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


def test_concurrent_orders_cannot_oversell(
    session: Session,
    session_factory: sessionmaker[Session],
    make_product: Callable[..., object],
    make_warehouse: Callable[..., object],
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    InventoryService(session).receive_stock(
        product_id=product.id, warehouse_id=warehouse.id, quantity=5
    )

    first, _ = service.create_order(
        customer_name="A", items=[OrderItemInput(product.id, warehouse.id, 5)]
    )
    second, _ = service.create_order(
        customer_name="B", items=[OrderItemInput(product.id, warehouse.id, 5)]
    )
    session.commit()

    results = _run(
        _place_in_thread, session_factory, [first.id, second.id], workers=2
    )

    assert sorted(results) == [PLACED, RESERVED], results

    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 5
    assert balance.quantity_reserved == 5


def test_concurrent_fulfilment_happens_only_once(
    session: Session,
    session_factory: sessionmaker[Session],
    make_product: Callable[..., object],
    make_warehouse: Callable[..., object],
) -> None:
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    InventoryService(session).receive_stock(
        product_id=product.id, warehouse_id=warehouse.id, quantity=10
    )
    order, _ = service.create_order(
        customer_name="A", items=[OrderItemInput(product.id, warehouse.id, 4)]
    )
    session.commit()
    service.place_order(order.id)
    session.commit()

    results = _run(_fulfill_in_thread, session_factory, [order.id, order.id], workers=2)

    assert sorted(results) == [INVALID, OK], results

    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 6
    assert balance.quantity_reserved == 0

    fulfillments = InventoryRepository(session).list_movements(
        product_id=product.id, warehouse_id=warehouse.id, movement_type="FULFILLMENT"
    )
    assert fulfillments.total == 1
