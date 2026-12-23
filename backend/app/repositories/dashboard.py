"""Read-only aggregation queries for the dashboard."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import Product, Warehouse
from app.models.enums import OrderStatus
from app.models.inventory import InventoryBalance, InventoryMovement
from app.models.order import Order

_PENDING_STATUSES = (
    OrderStatus.DRAFT.value,
    OrderStatus.PLACED.value,
    OrderStatus.RESERVED.value,
)


class DashboardRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def count_active_products(self) -> int:
        return int(
            self.session.scalar(
                select(func.count()).select_from(Product).where(Product.is_active.is_(True))
            )
            or 0
        )

    def count_active_warehouses(self) -> int:
        return int(
            self.session.scalar(
                select(func.count()).select_from(Warehouse).where(Warehouse.is_active.is_(True))
            )
            or 0
        )

    def count_pending_orders(self) -> int:
        return int(
            self.session.scalar(
                select(func.count()).select_from(Order).where(Order.status.in_(_PENDING_STATUSES))
            )
            or 0
        )

    def low_stock_positions(self, limit: int = 20) -> list[dict]:
        available = InventoryBalance.quantity_on_hand - InventoryBalance.quantity_reserved
        stmt = (
            select(
                Product.id.label("product_id"),
                Product.sku.label("sku"),
                Product.name.label("name"),
                InventoryBalance.warehouse_id.label("warehouse_id"),
                available.label("available"),
                Product.low_stock_threshold.label("threshold"),
            )
            .join(Product, Product.id == InventoryBalance.product_id)
            .where(Product.is_active.is_(True))
            .where(available <= Product.low_stock_threshold)
            .order_by(available.asc())
            .limit(limit)
        )
        return [dict(row) for row in self.session.execute(stmt).mappings().all()]

    def stock_by_warehouse(self) -> list[dict]:
        stmt = (
            select(
                Warehouse.id.label("warehouse_id"),
                Warehouse.name.label("warehouse"),
                func.coalesce(func.sum(InventoryBalance.quantity_on_hand), 0).label("on_hand"),
                func.coalesce(func.sum(InventoryBalance.quantity_reserved), 0).label("reserved"),
            )
            .join(InventoryBalance, InventoryBalance.warehouse_id == Warehouse.id)
            .group_by(Warehouse.id, Warehouse.name)
            .order_by(Warehouse.id)
        )
        return [dict(row) for row in self.session.execute(stmt).mappings().all()]

    def recent_movements(self, limit: int = 10) -> list[InventoryMovement]:
        stmt = select(InventoryMovement).order_by(InventoryMovement.id.desc()).limit(limit)
        return list(self.session.scalars(stmt).all())
