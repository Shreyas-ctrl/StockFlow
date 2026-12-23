"""Inventory correctness tests (run against real PostgreSQL)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    ConflictError,
    InsufficientStockError,
    NotFoundError,
    ValidationError,
)
from app.models.catalog import Product
from app.repositories.inventory import InventoryRepository
from app.services.inventory import InventoryService, StockLine


# --------------------------------------------------------------------------
# Receipts
# --------------------------------------------------------------------------
def test_receipt_increases_balance_and_writes_ledger(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)

    result = service.receive_stock(
        product_id=product.id, warehouse_id=warehouse.id, quantity=50, reason="PO-1"
    )
    session.commit()

    assert result.balance.quantity_on_hand == 50
    assert result.balance.quantity_reserved == 0
    assert result.movement.movement_type == "RECEIPT"
    assert result.movement.quantity_delta_on_hand == 50
    assert result.movement.quantity_delta_reserved == 0
    assert result.movement.on_hand_after == 50
    assert result.movement.reserved_after == 0


@pytest.mark.parametrize("quantity", [0, -1, -100])
def test_receipt_rejects_non_positive_quantity(session, make_product, make_warehouse, quantity):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)

    with pytest.raises(ValidationError):
        service.receive_stock(
            product_id=product.id, warehouse_id=warehouse.id, quantity=quantity
        )
    session.rollback()


def test_receipt_unknown_product(session, make_warehouse):
    warehouse = make_warehouse()
    service = InventoryService(session)
    with pytest.raises(NotFoundError):
        service.receive_stock(product_id=999999, warehouse_id=warehouse.id, quantity=5)
    session.rollback()


def test_receipt_unknown_warehouse(session, make_product):
    product = make_product()
    service = InventoryService(session)
    with pytest.raises(NotFoundError):
        service.receive_stock(product_id=product.id, warehouse_id=999999, quantity=5)
    session.rollback()


# --------------------------------------------------------------------------
# Adjustments
# --------------------------------------------------------------------------
def test_adjustment_applies_positive_and_negative(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=20)

    result = service.adjust_stock(
        product_id=product.id, warehouse_id=warehouse.id, quantity_delta=-5, reason="Damaged"
    )
    session.commit()

    assert result.balance.quantity_on_hand == 15
    assert result.movement.movement_type == "ADJUSTMENT"
    assert result.movement.quantity_delta_on_hand == -5


def test_adjustment_requires_reason(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=10)

    with pytest.raises(ValidationError):
        service.adjust_stock(
            product_id=product.id, warehouse_id=warehouse.id, quantity_delta=-1, reason="   "
        )
    session.rollback()


def test_adjustment_cannot_go_negative(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=3)

    with pytest.raises(InsufficientStockError):
        service.adjust_stock(
            product_id=product.id, warehouse_id=warehouse.id, quantity_delta=-5, reason="loss"
        )
    session.rollback()


def test_adjustment_cannot_drop_below_reserved(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=10)
    service.reserve([StockLine(product.id, warehouse.id, 8)])
    session.commit()

    with pytest.raises(InsufficientStockError):
        service.adjust_stock(
            product_id=product.id, warehouse_id=warehouse.id, quantity_delta=-5, reason="shrink"
        )
    session.rollback()


# --------------------------------------------------------------------------
# Reservation / release / fulfilment
# --------------------------------------------------------------------------
def test_reserve_moves_available_to_reserved(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=10)

    movements = service.reserve([StockLine(product.id, warehouse.id, 4)])
    session.commit()

    balance = service.get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 10
    assert balance.quantity_reserved == 4
    assert balance.quantity_available == 6
    assert movements[0].movement_type == "RESERVATION"


def test_reserve_insufficient_stock_is_atomic(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=10)
    session.commit()

    with pytest.raises(InsufficientStockError) as exc:
        service.reserve([StockLine(product.id, warehouse.id, 11)])
    session.rollback()

    assert exc.value.details[0]["available"] == 10
    balance = service.get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_reserved == 0
    assert balance.quantity_on_hand == 10


def test_release_returns_stock(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=10)
    service.reserve([StockLine(product.id, warehouse.id, 6)])
    session.commit()

    service.release([StockLine(product.id, warehouse.id, 6)])
    session.commit()

    balance = service.get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_reserved == 0
    assert balance.quantity_on_hand == 10


def test_release_more_than_reserved_is_rejected(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=10)
    service.reserve([StockLine(product.id, warehouse.id, 3)])
    session.commit()

    with pytest.raises(ConflictError):
        service.release([StockLine(product.id, warehouse.id, 5)])
    session.rollback()


def test_fulfill_deducts_on_hand_and_reserved(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=10)
    service.reserve([StockLine(product.id, warehouse.id, 4)])
    session.commit()

    movements = service.fulfill([StockLine(product.id, warehouse.id, 4)])
    session.commit()

    balance = service.get_balance_or_raise(product.id, warehouse.id)
    assert balance.quantity_on_hand == 6
    assert balance.quantity_reserved == 0
    assert movements[0].movement_type == "FULFILLMENT"
    assert movements[0].quantity_delta_on_hand == -4
    assert movements[0].quantity_delta_reserved == -4


# --------------------------------------------------------------------------
# Atomicity / rollback / multi-line
# --------------------------------------------------------------------------
def test_multiline_reserve_rolls_back_entirely_on_shortfall(
    session, make_product, make_warehouse
):
    in_stock = make_product(sku="A-1")
    out_of_stock = make_product(sku="B-1")
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=in_stock.id, warehouse_id=warehouse.id, quantity=5)
    session.commit()

    with pytest.raises(InsufficientStockError):
        service.reserve(
            [
                StockLine(in_stock.id, warehouse.id, 5),
                StockLine(out_of_stock.id, warehouse.id, 1),
            ]
        )
    session.rollback()

    a = service.get_balance_or_raise(in_stock.id, warehouse.id)
    assert a.quantity_reserved == 0
    assert InventoryRepository(session).list_movements(
        product_id=in_stock.id, warehouse_id=warehouse.id
    ).total == 1  # only the RECEIPT remains


# --------------------------------------------------------------------------
# Database constraints (defence in depth)
# --------------------------------------------------------------------------
def test_duplicate_sku_is_rejected_case_insensitively(session, make_product):
    make_product(sku="WIDGET-001")
    session.flush()

    session.add(
        Product(sku="widget-001", name="Dup", unit_price=Decimal("1.00"), unit_of_measure="UNIT")
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_check_constraint_blocks_negative_on_hand(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=5)
    session.commit()

    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "UPDATE inventory_balances SET quantity_on_hand = -1 "
                "WHERE product_id = :p AND warehouse_id = :w"
            ),
            {"p": product.id, "w": warehouse.id},
        )
        session.flush()
    session.rollback()


def test_check_constraint_blocks_reserved_above_on_hand(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=5)
    session.commit()

    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "UPDATE inventory_balances SET quantity_reserved = quantity_on_hand + 1 "
                "WHERE product_id = :p AND warehouse_id = :w"
            ),
            {"p": product.id, "w": warehouse.id},
        )
        session.flush()
    session.rollback()


def test_unknown_balance_raises_not_found(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)
    with pytest.raises(NotFoundError):
        service.get_balance_or_raise(product.id, warehouse.id)


# --------------------------------------------------------------------------
# Ledger <-> balance reconciliation
# --------------------------------------------------------------------------
def test_ledger_totals_match_balance(session, make_product, make_warehouse):
    product = make_product()
    warehouse = make_warehouse()
    service = InventoryService(session)

    service.receive_stock(product_id=product.id, warehouse_id=warehouse.id, quantity=100)
    service.adjust_stock(
        product_id=product.id, warehouse_id=warehouse.id, quantity_delta=-10, reason="shrink"
    )
    service.reserve([StockLine(product.id, warehouse.id, 30)])
    service.release([StockLine(product.id, warehouse.id, 5)])
    service.fulfill([StockLine(product.id, warehouse.id, 10)])
    session.commit()

    balance = service.get_balance_or_raise(product.id, warehouse.id)
    ledger_on_hand, ledger_reserved = InventoryRepository(session).ledger_totals(
        product.id, warehouse.id
    )

    assert ledger_on_hand == balance.quantity_on_hand == 80
    assert ledger_reserved == balance.quantity_reserved == 15
