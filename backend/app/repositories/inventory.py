"""Inventory data access: balances (with locking) and the movement ledger."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.enums import MovementType
from app.models.inventory import InventoryBalance, InventoryMovement
from app.repositories.common import Page, apply_order, paginate, sort_column

_MOVEMENT_SORT = {
    "id": InventoryMovement.id,
    "created_at": InventoryMovement.created_at,
}


class InventoryRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # ---- balances ---------------------------------------------------------
    def get_balance(self, product_id: int, warehouse_id: int) -> InventoryBalance | None:
        stmt = select(InventoryBalance).where(
            InventoryBalance.product_id == product_id,
            InventoryBalance.warehouse_id == warehouse_id,
        )
        return self.session.scalar(stmt)

    def lock_balance(self, product_id: int, warehouse_id: int) -> InventoryBalance:
        """Ensure a balance row exists, then lock it with ``SELECT ... FOR UPDATE``.

        The ``INSERT ... ON CONFLICT DO NOTHING`` guarantees the row exists even when
        two transactions race to create it; the subsequent ``FOR UPDATE`` serializes
        writers on that row.
        """
        self.session.execute(
            pg_insert(InventoryBalance)
            .values(
                product_id=product_id,
                warehouse_id=warehouse_id,
                quantity_on_hand=0,
                quantity_reserved=0,
            )
            .on_conflict_do_nothing(index_elements=["product_id", "warehouse_id"])
        )
        stmt = (
            select(InventoryBalance)
            .where(
                InventoryBalance.product_id == product_id,
                InventoryBalance.warehouse_id == warehouse_id,
            )
            .with_for_update(of=InventoryBalance)
        )
        return self.session.scalars(stmt).one()

    def lock_balances(
        self, keys: Iterable[tuple[int, int]]
    ) -> dict[tuple[int, int], InventoryBalance]:
        """Lock several balance rows in a deterministic order to avoid deadlocks."""
        locked: dict[tuple[int, int], InventoryBalance] = {}
        for product_id, warehouse_id in sorted(set(keys)):
            locked[(product_id, warehouse_id)] = self.lock_balance(product_id, warehouse_id)
        return locked

    def list_balances(
        self,
        *,
        product_id: int | None = None,
        warehouse_id: int | None = None,
        low_stock: bool | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Page:
        stmt = select(InventoryBalance)
        if product_id is not None:
            stmt = stmt.where(InventoryBalance.product_id == product_id)
        if warehouse_id is not None:
            stmt = stmt.where(InventoryBalance.warehouse_id == warehouse_id)
        if low_stock:
            stmt = stmt.join(Product, Product.id == InventoryBalance.product_id).where(
                InventoryBalance.quantity_on_hand - InventoryBalance.quantity_reserved
                <= Product.low_stock_threshold
            )
        stmt = stmt.order_by(InventoryBalance.product_id, InventoryBalance.warehouse_id)
        return paginate(self.session, stmt, page=page, page_size=page_size)

    def get_movement(self, movement_id: int) -> InventoryMovement | None:
        return self.session.get(InventoryMovement, movement_id)

    # ---- ledger -----------------------------------------------------------
    def add_movement(
        self,
        *,
        balance: InventoryBalance,
        movement_type: MovementType,
        delta_on_hand: int,
        delta_reserved: int,
        reference_type: str | None = None,
        reference_id: int | None = None,
        order_item_id: int | None = None,
        reason: str | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> InventoryMovement:
        movement = InventoryMovement(
            product_id=balance.product_id,
            warehouse_id=balance.warehouse_id,
            movement_type=movement_type.value,
            quantity_delta_on_hand=delta_on_hand,
            quantity_delta_reserved=delta_reserved,
            on_hand_after=balance.quantity_on_hand,
            reserved_after=balance.quantity_reserved,
            reference_type=reference_type,
            reference_id=reference_id,
            order_item_id=order_item_id,
            reason=reason,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.session.add(movement)
        self.session.flush()
        return movement

    def list_movements(
        self,
        *,
        product_id: int | None = None,
        warehouse_id: int | None = None,
        movement_type: str | None = None,
        reference_type: str | None = None,
        reference_id: int | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        sort: str | None = None,
        order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> Page:
        stmt = select(InventoryMovement)
        if product_id is not None:
            stmt = stmt.where(InventoryMovement.product_id == product_id)
        if warehouse_id is not None:
            stmt = stmt.where(InventoryMovement.warehouse_id == warehouse_id)
        if movement_type is not None:
            stmt = stmt.where(InventoryMovement.movement_type == movement_type)
        if reference_type is not None:
            stmt = stmt.where(InventoryMovement.reference_type == reference_type)
        if reference_id is not None:
            stmt = stmt.where(InventoryMovement.reference_id == reference_id)
        if created_from is not None:
            stmt = stmt.where(InventoryMovement.created_at >= created_from)
        if created_to is not None:
            stmt = stmt.where(InventoryMovement.created_at <= created_to)
        stmt = apply_order(
            stmt, sort_column(InventoryMovement, sort, _MOVEMENT_SORT, "created_at"), order
        )
        return paginate(self.session, stmt, page=page, page_size=page_size)

    def ledger_totals(self, product_id: int, warehouse_id: int) -> tuple[int, int]:
        """Sum ledger deltas for reconciliation: (sum_on_hand, sum_reserved)."""
        from sqlalchemy import func

        stmt = select(
            func.coalesce(func.sum(InventoryMovement.quantity_delta_on_hand), 0),
            func.coalesce(func.sum(InventoryMovement.quantity_delta_reserved), 0),
        ).where(
            InventoryMovement.product_id == product_id,
            InventoryMovement.warehouse_id == warehouse_id,
        )
        on_hand, reserved = self.session.execute(stmt).one()
        return int(on_hand), int(reserved)
