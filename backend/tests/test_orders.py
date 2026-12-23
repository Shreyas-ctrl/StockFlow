"""Order engine tests: creation, state machine, reservations, fulfilment."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.exceptions import InvalidStateTransitionError, NotFoundError, ValidationError
from app.models.enums import OrderStatus, ReservationStatus
from app.repositories.inventory import InventoryRepository
from app.repositories.orders import OrderRepository
from app.services.inventory import InventoryService
from app.services.orders import OrderItemInput, OrderService


def _receive(session, product_id: int, warehouse_id: int, quantity: int) -> None:
    InventoryService(session).receive_stock(
        product_id=product_id, warehouse_id=warehouse_id, quantity=quantity
    )
    session.commit()


# --------------------------------------------------------------------------
# Creation
# --------------------------------------------------------------------------
def test_create_draft_order_computes_totals(session, make_product, make_warehouse):
    product = make_product(unit_price=Decimal("10.00"))
    warehouse = make_warehouse()
    service = OrderService(session)

    order, replayed = service.create_order(
        customer_name="Acme Retail",
        items=[OrderItemInput(product.id, warehouse.id, 3)],
    )
    session.commit()

    assert replayed is False
    assert order.status == OrderStatus.DRAFT.value
    assert order.total_amount == Decimal("30.00")
    assert len(order.items) == 1
    assert order.items[0].unit_price == Decimal("10.00")
    assert order.items[0].line_total == Decimal("30.00")
    assert order.history[0].to_status == OrderStatus.DRAFT.value


def test_create_order_rejects_empty_items(session, make_product, make_warehouse):
    service = OrderService(session)
    with pytest.raises(ValidationError):
        service.create_order(customer_name="Acme", items=[])
    session.rollback()


def test_create_order_rejects_duplicate_lines(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    with pytest.raises(ValidationError):
        service.create_order(
            customer_name="Acme",
            items=[
                OrderItemInput(product.id, warehouse.id, 1),
                OrderItemInput(product.id, warehouse.id, 2),
            ],
        )
    session.rollback()


def test_create_order_rejects_unknown_product(session, make_warehouse):
    warehouse = make_warehouse()
    service = OrderService(session)
    with pytest.raises(NotFoundError):
        service.create_order(
            customer_name="Acme", items=[OrderItemInput(999999, warehouse.id, 1)]
        )
    session.rollback()


# --------------------------------------------------------------------------
# Placement + reservation
# --------------------------------------------------------------------------
def test_place_reserves_stock_and_records_history(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 10)

    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 4)]
    )
    session.commit()

    result = service.place_order(order.id)
    session.commit()

    assert result.reservation_failed is False
    assert result.order.status == OrderStatus.RESERVED.value
    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 10
    assert balance.quantity_reserved == 4
    assert result.order.items[0].reservation.status == ReservationStatus.ACTIVE.value
    statuses = [(h.from_status, h.to_status) for h in result.order.history]
    assert ("DRAFT", "PLACED") in statuses
    assert ("PLACED", "RESERVED") in statuses


def test_place_with_insufficient_stock_keeps_order_placed(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 2)

    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 5)]
    )
    session.commit()

    result = service.place_order(order.id)
    session.commit()

    assert result.reservation_failed is True
    assert result.order.status == OrderStatus.PLACED.value
    assert result.failure_details[0]["available"] == 2

    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_reserved == 0
    assert InventoryRepository(session).list_movements(
        product_id=product.id, warehouse_id=warehouse.id, movement_type="RESERVATION"
    ).total == 0
    assert any(h.reason and h.reason.startswith("RESERVATION_FAILED") for h in result.order.history)


def test_reserve_retry_succeeds_after_stock_arrives(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 2)

    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 5)]
    )
    session.commit()
    service.place_order(order.id)
    session.commit()

    _receive(session, product.id, warehouse.id, 10)
    reserved = service.reserve_order(order.id)
    session.commit()

    assert reserved.status == OrderStatus.RESERVED.value
    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_reserved == 5


def test_place_twice_is_invalid(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 10)
    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 1)]
    )
    session.commit()
    service.place_order(order.id)
    session.commit()

    with pytest.raises(InvalidStateTransitionError):
        service.place_order(order.id)
    session.rollback()


# --------------------------------------------------------------------------
# Cancellation
# --------------------------------------------------------------------------
def test_cancel_reserved_order_releases_stock(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 10)
    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 6)]
    )
    session.commit()
    service.place_order(order.id)
    session.commit()

    cancelled = service.cancel_order(order.id, reason="customer changed mind")
    session.commit()

    assert cancelled.status == OrderStatus.CANCELLED.value
    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_reserved == 0
    assert balance.quantity_on_hand == 10
    assert cancelled.items[0].reservation.status == ReservationStatus.RELEASED.value


def test_cancel_draft_order(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 1)]
    )
    session.commit()
    cancelled = service.cancel_order(order.id)
    session.commit()
    assert cancelled.status == OrderStatus.CANCELLED.value


# --------------------------------------------------------------------------
# Fulfilment
# --------------------------------------------------------------------------
def test_fulfill_deducts_on_hand_and_closes_reservation(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 10)
    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 4)]
    )
    session.commit()
    service.place_order(order.id)
    session.commit()

    fulfilled = service.fulfill_order(order.id)
    session.commit()

    assert fulfilled.status == OrderStatus.FULFILLED.value
    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 6
    assert balance.quantity_reserved == 0
    assert fulfilled.items[0].reservation.status == ReservationStatus.FULFILLED.value


def test_fulfill_twice_is_invalid_and_does_not_double_deduct(
    session, make_product, make_warehouse
):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 10)
    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 4)]
    )
    session.commit()
    service.place_order(order.id)
    service.fulfill_order(order.id)
    session.commit()

    with pytest.raises(InvalidStateTransitionError):
        service.fulfill_order(order.id)
    session.rollback()

    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 6
    assert balance.quantity_reserved == 0


def test_fulfill_draft_order_is_invalid(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 1)]
    )
    session.commit()
    with pytest.raises(InvalidStateTransitionError):
        service.fulfill_order(order.id)
    session.rollback()


def test_cancel_after_fulfil_is_invalid(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 10)
    order, _ = service.create_order(
        customer_name="Acme", items=[OrderItemInput(product.id, warehouse.id, 2)]
    )
    session.commit()
    service.place_order(order.id)
    service.fulfill_order(order.id)
    session.commit()

    with pytest.raises(InvalidStateTransitionError):
        service.cancel_order(order.id)
    session.rollback()


# --------------------------------------------------------------------------
# Reconciliation after a full lifecycle
# --------------------------------------------------------------------------
def test_full_lifecycle_keeps_ledger_and_balance_in_sync(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = OrderService(session)
    _receive(session, product.id, warehouse.id, 100)

    reserved_order, _ = service.create_order(
        customer_name="A", items=[OrderItemInput(product.id, warehouse.id, 20)]
    )
    cancelled_order, _ = service.create_order(
        customer_name="B", items=[OrderItemInput(product.id, warehouse.id, 15)]
    )
    session.commit()

    service.place_order(reserved_order.id)
    service.place_order(cancelled_order.id)
    service.cancel_order(cancelled_order.id)
    service.fulfill_order(reserved_order.id)
    session.commit()

    balance = InventoryService(session).get_balance_or_raise(product.id, warehouse.id)
    ledger_on_hand, ledger_reserved = InventoryRepository(session).ledger_totals(
        product.id, warehouse.id
    )

    assert balance.quantity_on_hand == 80  # 100 - 20 fulfilled
    assert balance.quantity_reserved == 0
    assert ledger_on_hand == balance.quantity_on_hand
    assert ledger_reserved == balance.quantity_reserved

    fulfilled = OrderRepository(session).get(reserved_order.id)
    cancelled = OrderRepository(session).get(cancelled_order.id)
    assert fulfilled.status == OrderStatus.FULFILLED.value
    assert cancelled.status == OrderStatus.CANCELLED.value
