"""Dashboard summary schemas (all values computed from the database)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.inventory import MovementOut


class LowStockItem(BaseModel):
    product_id: int
    sku: str
    name: str
    warehouse_id: int
    available: int
    threshold: int


class WarehouseStock(BaseModel):
    warehouse_id: int
    warehouse: str
    on_hand: int
    reserved: int


class DashboardSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    active_products: int
    active_warehouses: int
    pending_orders: int
    low_stock_products: list[LowStockItem] = Field(default_factory=list)
    stock_by_warehouse: list[WarehouseStock] = Field(default_factory=list)
    recent_movements: list[MovementOut] = Field(default_factory=list)
