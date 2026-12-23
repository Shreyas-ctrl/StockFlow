"""Inventory service: the single, transactional gateway for all stock changes.

Every mutation follows the same recipe:
    1. validate the request,
    2. lock the relevant ``inventory_balances`` row(s) with ``SELECT ... FOR UPDATE``,
    3. re-check the invariant against the *locked* values,
    4. mutate the balance and append a ledger row (same transaction).

The caller owns the transaction boundary (commit / rollback).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictError,
    InsufficientStockError,
    NotFoundError,
    ValidationError,
)
from app.models.catalog import Product, Warehouse
from app.models.enums import MovementType
from app.models.inventory import InventoryBalance, InventoryMovement
from app.repositories.audit import AuditRepository
from app.repositories.catalog import ProductRepository, WarehouseRepository
from app.repositories.inventory import InventoryRepository


@dataclass(frozen=True)
class StockLine:
    """A requested quantity of one product from one warehouse."""

    product_id: int
    warehouse_id: int
    quantity: int
    order_item_id: int | None = None


@dataclass
class StockOperationResult:
    balance: InventoryBalance
    movement: InventoryMovement


class InventoryService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.balances = InventoryRepository(session)
        self.products = ProductRepository(session)
        self.warehouses = WarehouseRepository(session)
        self.audit = AuditRepository(session)

    # ---- validation helpers ----------------------------------------------
    def _require_active_product(self, product_id: int) -> Product:
        product = self.products.get(product_id)
        if product is None:
            raise NotFoundError(f"Product {product_id} not found")
        if not product.is_active:
            raise ValidationError(f"Product {product_id} is inactive")
        return product

    def _require_active_warehouse(self, warehouse_id: int) -> Warehouse:
        warehouse = self.warehouses.get(warehouse_id)
        if warehouse is None:
            raise NotFoundError(f"Warehouse {warehouse_id} not found")
        if not warehouse.is_active:
            raise ValidationError(f"Warehouse {warehouse_id} is inactive")
        return warehouse

    @staticmethod
    def _validate_quantity(quantity: int, field: str = "quantity") -> None:
        if quantity is None or quantity <= 0:
            raise ValidationError(
                f"{field} must be a positive integer",
                details=[{"field": field, "message": "must be greater than 0"}],
            )

    def get_balance_or_raise(self, product_id: int, warehouse_id: int) -> InventoryBalance:
        balance = self.balances.get_balance(product_id, warehouse_id)
        if balance is None:
            raise NotFoundError(
                f"No inventory balance for product {product_id} in warehouse {warehouse_id}"
            )
        return balance

    # ---- operations -------------------------------------------------------
    def receive_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        reason: str | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> StockOperationResult:
        self._validate_quantity(quantity)
        self._require_active_product(product_id)
        self._require_active_warehouse(warehouse_id)

        balance = self.balances.lock_balance(product_id, warehouse_id)
        balance.quantity_on_hand += quantity

        movement = self.balances.add_movement(
            balance=balance,
            movement_type=MovementType.RECEIPT,
            delta_on_hand=quantity,
            delta_reserved=0,
            reference_type="MANUAL",
            reason=reason,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.audit.add(
            action="STOCK_RECEIVED",
            entity_type="inventory_balance",
            entity_id=balance.id,
            actor_user_id=actor_user_id,
            metadata={"product_id": product_id, "warehouse_id": warehouse_id, "quantity": quantity},
            request_id=request_id,
        )
        self.session.flush()
        return StockOperationResult(balance=balance, movement=movement)

    def adjust_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity_delta: int,
        reason: str,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> StockOperationResult:
        if quantity_delta == 0:
            raise ValidationError(
                "quantity_delta must not be zero",
                details=[{"field": "quantity_delta", "message": "must not be zero"}],
            )
        if not reason or not reason.strip():
            raise ValidationError(
                "reason is required for adjustments",
                details=[{"field": "reason", "message": "must not be empty"}],
            )
        self._require_active_product(product_id)
        self._require_active_warehouse(warehouse_id)

        balance = self.balances.lock_balance(product_id, warehouse_id)
        new_on_hand = balance.quantity_on_hand + quantity_delta
        if new_on_hand < 0:
            raise InsufficientStockError(
                "Adjustment would make on-hand stock negative",
                details=[
                    {
                        "product_id": product_id,
                        "warehouse_id": warehouse_id,
                        "on_hand": balance.quantity_on_hand,
                        "delta": quantity_delta,
                    }
                ],
            )
        if new_on_hand < balance.quantity_reserved:
            raise InsufficientStockError(
                "Adjustment would drop on-hand stock below reserved stock",
                details=[
                    {
                        "product_id": product_id,
                        "warehouse_id": warehouse_id,
                        "on_hand": new_on_hand,
                        "reserved": balance.quantity_reserved,
                    }
                ],
            )
        balance.quantity_on_hand = new_on_hand

        movement = self.balances.add_movement(
            balance=balance,
            movement_type=MovementType.ADJUSTMENT,
            delta_on_hand=quantity_delta,
            delta_reserved=0,
            reference_type="MANUAL",
            reason=reason.strip(),
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.audit.add(
            action="STOCK_ADJUSTED",
            entity_type="inventory_balance",
            entity_id=balance.id,
            actor_user_id=actor_user_id,
            metadata={
                "product_id": product_id,
                "warehouse_id": warehouse_id,
                "delta": quantity_delta,
                "reason": reason,
            },
            request_id=request_id,
        )
        self.session.flush()
        return StockOperationResult(balance=balance, movement=movement)

    def reserve(
        self,
        lines: Sequence[StockLine],
        *,
        reference_id: int | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> list[InventoryMovement]:
        """Atomically reserve stock for every line, or none at all."""
        lines = self._prepare_lines(lines)
        keys = [(line.product_id, line.warehouse_id) for line in lines]
        locked = self.balances.lock_balances(keys)

        shortfalls = []
        for line in lines:
            balance = locked[(line.product_id, line.warehouse_id)]
            if balance.quantity_available < line.quantity:
                shortfalls.append(
                    {
                        "product_id": line.product_id,
                        "warehouse_id": line.warehouse_id,
                        "requested": line.quantity,
                        "available": balance.quantity_available,
                    }
                )
        if shortfalls:
            raise InsufficientStockError(
                "Insufficient available stock to reserve", details=shortfalls
            )

        movements: list[InventoryMovement] = []
        for line in lines:
            balance = locked[(line.product_id, line.warehouse_id)]
            balance.quantity_reserved += line.quantity
            movements.append(
                self.balances.add_movement(
                    balance=balance,
                    movement_type=MovementType.RESERVATION,
                    delta_on_hand=0,
                    delta_reserved=line.quantity,
                    reference_type="ORDER",
                    reference_id=reference_id,
                    order_item_id=line.order_item_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                )
            )
        self.session.flush()
        return movements

    def release(
        self,
        lines: Sequence[StockLine],
        *,
        reference_id: int | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> list[InventoryMovement]:
        lines = self._prepare_lines(lines)
        keys = [(line.product_id, line.warehouse_id) for line in lines]
        locked = self.balances.lock_balances(keys)

        for line in lines:
            balance = locked[(line.product_id, line.warehouse_id)]
            if balance.quantity_reserved < line.quantity:
                raise ConflictError(
                    "Cannot release more stock than is currently reserved",
                    details=[
                        {
                            "product_id": line.product_id,
                            "warehouse_id": line.warehouse_id,
                            "requested": line.quantity,
                            "reserved": balance.quantity_reserved,
                        }
                    ],
                )

        movements: list[InventoryMovement] = []
        for line in lines:
            balance = locked[(line.product_id, line.warehouse_id)]
            balance.quantity_reserved -= line.quantity
            movements.append(
                self.balances.add_movement(
                    balance=balance,
                    movement_type=MovementType.RELEASE,
                    delta_on_hand=0,
                    delta_reserved=-line.quantity,
                    reference_type="ORDER",
                    reference_id=reference_id,
                    order_item_id=line.order_item_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                )
            )
        self.session.flush()
        return movements

    def fulfill(
        self,
        lines: Sequence[StockLine],
        *,
        reference_id: int | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> list[InventoryMovement]:
        lines = self._prepare_lines(lines)
        keys = [(line.product_id, line.warehouse_id) for line in lines]
        locked = self.balances.lock_balances(keys)

        for line in lines:
            balance = locked[(line.product_id, line.warehouse_id)]
            if balance.quantity_reserved < line.quantity:
                raise ConflictError(
                    "Cannot fulfil more stock than is currently reserved",
                    details=[
                        {
                            "product_id": line.product_id,
                            "warehouse_id": line.warehouse_id,
                            "requested": line.quantity,
                            "reserved": balance.quantity_reserved,
                        }
                    ],
                )

        movements: list[InventoryMovement] = []
        for line in lines:
            balance = locked[(line.product_id, line.warehouse_id)]
            balance.quantity_reserved -= line.quantity
            balance.quantity_on_hand -= line.quantity
            movements.append(
                self.balances.add_movement(
                    balance=balance,
                    movement_type=MovementType.FULFILLMENT,
                    delta_on_hand=-line.quantity,
                    delta_reserved=-line.quantity,
                    reference_type="ORDER",
                    reference_id=reference_id,
                    order_item_id=line.order_item_id,
                    actor_user_id=actor_user_id,
                    request_id=request_id,
                )
            )
        self.session.flush()
        return movements

    # ---- helpers ----------------------------------------------------------
    def _prepare_lines(self, lines: Sequence[StockLine]) -> list[StockLine]:
        if not lines:
            raise ValidationError("At least one stock line is required")
        prepared = list(lines)
        keys = [(line.product_id, line.warehouse_id) for line in prepared]
        if len(set(keys)) != len(keys):
            raise ValidationError("Duplicate product/warehouse lines are not allowed")
        for line in prepared:
            self._validate_quantity(line.quantity)
            self._require_active_product(line.product_id)
            self._require_active_warehouse(line.warehouse_id)
        return prepared
