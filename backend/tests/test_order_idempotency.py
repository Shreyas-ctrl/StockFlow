"""Idempotent order creation, including a concurrent duplicate-request race."""

from __future__ import annotations

import threading

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.order import Order
from app.services.orders import OrderItemInput, OrderService


def _order_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Order)) or 0


def test_same_idempotency_key_returns_same_order(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)

    first, replayed_first = service.create_order(
        customer_name="Acme",
        items=[OrderItemInput(product.id, warehouse.id, 1)],
        idempotency_key="KEY-1",
    )
    session.commit()
    second, replayed_second = service.create_order(
        customer_name="Acme",
        items=[OrderItemInput(product.id, warehouse.id, 1)],
        idempotency_key="KEY-1",
    )
    session.commit()

    assert replayed_first is False
    assert replayed_second is True
    assert first.id == second.id
    assert _order_count(session) == 1


def test_different_keys_create_different_orders(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)

    a, _ = service.create_order(
        customer_name="Acme",
        items=[OrderItemInput(product.id, warehouse.id, 1)],
        idempotency_key="KEY-A",
    )
    b, _ = service.create_order(
        customer_name="Acme",
        items=[OrderItemInput(product.id, warehouse.id, 1)],
        idempotency_key="KEY-B",
    )
    session.commit()

    assert a.id != b.id
    assert _order_count(session) == 2


def _create_in_thread(
    session_factory: sessionmaker[Session],
    *,
    product_id: int,
    warehouse_id: int,
    key: str,
    barrier: threading.Barrier,
    results: list[object],
    index: int,
) -> None:
    with session_factory() as session:
        service = OrderService(session)
        barrier.wait(timeout=30)
        try:
            order, _ = service.create_order(
                customer_name="Acme",
                items=[OrderItemInput(product_id, warehouse_id, 1)],
                idempotency_key=key,
            )
            session.commit()
            results[index] = order.id
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            results[index] = f"error:{type(exc).__name__}:{exc}"


def test_concurrent_duplicate_keys_create_one_order(
    session, session_factory, make_product, make_warehouse
):
    product = make_product()
    warehouse = make_warehouse()
    session.commit()

    barrier = threading.Barrier(2)
    results: list[object] = [None, None]
    threads = [
        threading.Thread(
            target=_create_in_thread,
            kwargs={
                "session_factory": session_factory,
                "product_id": product.id,
                "warehouse_id": warehouse.id,
                "key": "KEY-CONCURRENT",
                "barrier": barrier,
                "results": results,
                "index": index,
            },
        )
        for index in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert results[0] == results[1], results
    assert isinstance(results[0], int), results
    assert _order_count(session) == 1
