"""Catalogue service: products and warehouses (reference data)."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models.catalog import Product, Warehouse
from app.repositories.audit import AuditRepository
from app.repositories.catalog import ProductRepository, WarehouseRepository
from app.repositories.common import Page


class CatalogService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.products = ProductRepository(session)
        self.warehouses = WarehouseRepository(session)
        self.audit = AuditRepository(session)

    # ---- products ---------------------------------------------------------
    def get_product_or_raise(self, product_id: int) -> Product:
        product = self.products.get(product_id)
        if product is None:
            raise NotFoundError(f"Product {product_id} not found")
        return product

    def list_products(self, **kwargs: object) -> Page:
        return self.products.list(**kwargs)  # type: ignore[arg-type]

    def create_product(
        self,
        *,
        sku: str,
        name: str,
        unit_price: Decimal,
        description: str | None = None,
        unit_of_measure: str = "UNIT",
        low_stock_threshold: int = 0,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> Product:
        sku = sku.strip()
        if self.products.get_by_sku(sku) is not None:
            raise ConflictError(f"A product with SKU {sku} already exists")

        product = Product(
            sku=sku,
            name=name.strip(),
            description=description,
            unit_price=unit_price,
            unit_of_measure=unit_of_measure.strip().upper(),
            low_stock_threshold=low_stock_threshold,
            is_active=True,
        )
        try:
            self.products.add(product)
        except IntegrityError as exc:
            raise ConflictError(f"A product with SKU {sku} already exists") from exc

        self.audit.add(
            action="PRODUCT_CREATED",
            entity_type="product",
            entity_id=product.id,
            actor_user_id=actor_user_id,
            metadata={"sku": product.sku},
            request_id=request_id,
        )
        self.session.flush()
        return product

    def update_product(
        self,
        product_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        unit_price: Decimal | None = None,
        unit_of_measure: str | None = None,
        low_stock_threshold: int | None = None,
        is_active: bool | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> Product:
        product = self.get_product_or_raise(product_id)
        if name is not None:
            product.name = name.strip()
        if description is not None:
            product.description = description
        if unit_price is not None:
            product.unit_price = unit_price
        if unit_of_measure is not None:
            product.unit_of_measure = unit_of_measure.strip().upper()
        if low_stock_threshold is not None:
            product.low_stock_threshold = low_stock_threshold
        if is_active is not None:
            product.is_active = is_active

        self.audit.add(
            action="PRODUCT_UPDATED",
            entity_type="product",
            entity_id=product.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.session.flush()
        return product

    # ---- warehouses -------------------------------------------------------
    def get_warehouse_or_raise(self, warehouse_id: int) -> Warehouse:
        warehouse = self.warehouses.get(warehouse_id)
        if warehouse is None:
            raise NotFoundError(f"Warehouse {warehouse_id} not found")
        return warehouse

    def list_warehouses(self, **kwargs: object) -> Page:
        return self.warehouses.list(**kwargs)  # type: ignore[arg-type]

    def create_warehouse(
        self,
        *,
        code: str,
        name: str,
        address_line: str | None = None,
        city: str | None = None,
        country: str | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> Warehouse:
        code = code.strip().upper()
        if self.warehouses.get_by_code(code) is not None:
            raise ConflictError(f"A warehouse with code {code} already exists")
        if not name.strip():
            raise ValidationError("name is required")

        warehouse = Warehouse(
            code=code,
            name=name.strip(),
            address_line=address_line,
            city=city,
            country=country,
            is_active=True,
        )
        try:
            self.warehouses.add(warehouse)
        except IntegrityError as exc:
            raise ConflictError(f"A warehouse with code {code} already exists") from exc

        self.audit.add(
            action="WAREHOUSE_CREATED",
            entity_type="warehouse",
            entity_id=warehouse.id,
            actor_user_id=actor_user_id,
            metadata={"code": warehouse.code},
            request_id=request_id,
        )
        self.session.flush()
        return warehouse

    def update_warehouse(
        self,
        warehouse_id: int,
        *,
        name: str | None = None,
        address_line: str | None = None,
        city: str | None = None,
        country: str | None = None,
        is_active: bool | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> Warehouse:
        warehouse = self.get_warehouse_or_raise(warehouse_id)
        if name is not None:
            warehouse.name = name.strip()
        if address_line is not None:
            warehouse.address_line = address_line
        if city is not None:
            warehouse.city = city
        if country is not None:
            warehouse.country = country
        if is_active is not None:
            warehouse.is_active = is_active

        self.audit.add(
            action="WAREHOUSE_UPDATED",
            entity_type="warehouse",
            entity_id=warehouse.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.session.flush()
        return warehouse
