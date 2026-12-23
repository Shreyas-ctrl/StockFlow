"""Repositories for products and warehouses."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.catalog import Product, Warehouse
from app.repositories.common import Page, apply_order, paginate, sort_column

_PRODUCT_SORT = {
    "id": Product.id,
    "sku": Product.sku,
    "name": Product.name,
    "unit_price": Product.unit_price,
    "created_at": Product.created_at,
}

_WAREHOUSE_SORT = {
    "id": Warehouse.id,
    "code": Warehouse.code,
    "name": Warehouse.name,
    "created_at": Warehouse.created_at,
}


class ProductRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, product_id: int) -> Product | None:
        return self.session.get(Product, product_id)

    def get_or_raise(self, product_id: int) -> Product:
        product = self.get(product_id)
        if product is None:
            raise NotFoundError(f"Product {product_id} not found")
        return product

    def get_by_sku(self, sku: str) -> Product | None:
        stmt = select(Product).where(func.lower(Product.sku) == sku.lower())
        return self.session.scalar(stmt)

    def list(
        self,
        *,
        q: str | None = None,
        is_active: bool | None = None,
        sort: str | None = None,
        order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> Page:
        stmt = select(Product)
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(or_(Product.name.ilike(pattern), Product.sku.ilike(pattern)))
        if is_active is not None:
            stmt = stmt.where(Product.is_active.is_(is_active))
        stmt = apply_order(stmt, sort_column(Product, sort, _PRODUCT_SORT, "created_at"), order)
        return paginate(self.session, stmt, page=page, page_size=page_size)

    def add(self, product: Product) -> Product:
        self.session.add(product)
        self.session.flush()
        return product


class WarehouseRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, warehouse_id: int) -> Warehouse | None:
        return self.session.get(Warehouse, warehouse_id)

    def get_or_raise(self, warehouse_id: int) -> Warehouse:
        warehouse = self.get(warehouse_id)
        if warehouse is None:
            raise NotFoundError(f"Warehouse {warehouse_id} not found")
        return warehouse

    def get_by_code(self, code: str) -> Warehouse | None:
        return self.session.scalar(select(Warehouse).where(Warehouse.code == code))

    def list(
        self,
        *,
        q: str | None = None,
        is_active: bool | None = None,
        sort: str | None = None,
        order: str = "asc",
        page: int = 1,
        page_size: int = 20,
    ) -> Page:
        stmt = select(Warehouse)
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(
                or_(Warehouse.name.ilike(pattern), Warehouse.code.ilike(pattern))
            )
        if is_active is not None:
            stmt = stmt.where(Warehouse.is_active.is_(is_active))
        stmt = apply_order(stmt, sort_column(Warehouse, sort, _WAREHOUSE_SORT, "code"), order)
        return paginate(self.session, stmt, page=page, page_size=page_size)

    def add(self, warehouse: Warehouse) -> Warehouse:
        self.session.add(warehouse)
        self.session.flush()
        return warehouse
