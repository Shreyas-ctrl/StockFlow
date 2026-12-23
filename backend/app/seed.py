"""Reproducible, idempotent development seed data.

Run with::

    python -m app.seed

The script is safe to run repeatedly: it looks up existing rows by their natural
keys (role name, email, SKU, warehouse code) and only inserts what is missing.
Initial stock is booked through :class:`InventoryService` so the ledger reconciles
from the very first receipt.

The passwords below are DEVELOPMENT-ONLY fixtures, not secrets.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.catalog import Product, Warehouse
from app.models.enums import RoleName
from app.models.user import Role, User, UserRole
from app.repositories.inventory import InventoryRepository
from app.services.inventory import InventoryService

logger = logging.getLogger("app.seed")

ROLE_DEFINITIONS: list[tuple[RoleName, str]] = [
    (RoleName.ADMINISTRATOR, "Full platform access, including user management."),
    (RoleName.INVENTORY_MANAGER, "Manages products, warehouses, receipts and adjustments."),
    (RoleName.ORDER_OPERATOR, "Creates, places, cancels and fulfils orders."),
]

USER_DEFINITIONS: list[tuple[str, str, RoleName, str]] = [
    ("admin@stockflow.dev", "Ada Admin", RoleName.ADMINISTRATOR, "Admin@12345"),
    ("manager@stockflow.dev", "Ivy Manager", RoleName.INVENTORY_MANAGER, "Manager@12345"),
    ("operator@stockflow.dev", "Omar Operator", RoleName.ORDER_OPERATOR, "Operator@12345"),
]

WAREHOUSE_DEFINITIONS: list[tuple[str, str, str, str]] = [
    ("WH-DEL", "Delhi Distribution Centre", "New Delhi", "IN"),
    ("WH-MUM", "Mumbai Distribution Centre", "Mumbai", "IN"),
    ("WH-BLR", "Bengaluru Distribution Centre", "Bengaluru", "IN"),
    ("WH-CHN", "Chennai Distribution Centre", "Chennai", "IN"),
    ("WH-PUN", "Pune Distribution Centre", "Pune", "IN"),
]

PRODUCT_DEFINITIONS: list[tuple[str, str, str, str, int, str]] = [
    # sku, name, price, uom, low_stock_threshold, description
    ("WIDGET-001", "Blue Widget", "19.99", "UNIT", 25, "Standard blue widget"),
    ("WIDGET-002", "Red Widget", "21.50", "UNIT", 25, "Standard red widget"),
    ("WIDGET-003", "Green Widget", "22.75", "UNIT", 25, "Standard green widget"),
    ("GADGET-001", "Base Gadget", "149.00", "UNIT", 10, "Entry-level gadget"),
    ("GADGET-002", "Pro Gadget", "299.00", "UNIT", 8, "Professional gadget"),
    ("GADGET-003", "Mini Gadget", "89.50", "UNIT", 15, "Compact gadget"),
    ("TOOL-001", "Torque Wrench", "45.00", "UNIT", 20, "Calibrated torque wrench"),
    ("TOOL-002", "Screwdriver Set", "25.00", "SET", 30, "12-piece screwdriver set"),
    ("TOOL-003", "Pliers", "18.00", "UNIT", 40, "Combination pliers"),
    ("CABLE-001", "USB-C Cable 1m", "7.99", "UNIT", 100, "USB-C to USB-C cable"),
    ("CABLE-002", "HDMI Cable 2m", "12.99", "UNIT", 60, "HDMI 2.1 cable"),
    ("CABLE-003", "Ethernet Cable 5m", "6.50", "UNIT", 80, "Cat6 ethernet cable"),
    ("PACK-001", "Shipping Box (S)", "1.20", "UNIT", 200, "Small corrugated box"),
    ("PACK-002", "Shipping Box (M)", "1.80", "UNIT", 200, "Medium corrugated box"),
    ("PACK-003", "Bubble Wrap Roll", "15.00", "ROLL", 20, "Protective packaging roll"),
    ("POWER-001", "Power Adapter 65W", "49.99", "UNIT", 20, "65W USB-C power adapter"),
    ("POWER-002", "Power Strip 4-Way", "24.00", "UNIT", 35, "Surge-protected power strip"),
    ("SAFE-001", "Safety Gloves", "9.75", "PAIR", 50, "Cut-resistant work gloves"),
    ("SAFE-002", "Safety Goggles", "14.25", "UNIT", 40, "Impact-resistant goggles"),
    ("CLEAN-001", "Isopropyl Alcohol 1L", "11.00", "BOTTLE", 25, "99% isopropyl alcohol"),
]

# (sku, warehouse code, quantity)
INITIAL_STOCK: list[tuple[str, str, int]] = [
    ("WIDGET-001", "WH-DEL", 200),
    ("WIDGET-001", "WH-MUM", 150),
    ("WIDGET-002", "WH-DEL", 120),
    ("WIDGET-003", "WH-BLR", 90),
    ("GADGET-001", "WH-DEL", 40),
    ("GADGET-002", "WH-MUM", 25),
    ("GADGET-003", "WH-BLR", 60),
    ("TOOL-001", "WH-DEL", 80),
    ("TOOL-002", "WH-CHN", 100),
    ("TOOL-003", "WH-PUN", 150),
    ("CABLE-001", "WH-DEL", 500),
    ("CABLE-002", "WH-MUM", 300),
    ("CABLE-003", "WH-BLR", 220),
    ("PACK-001", "WH-DEL", 1000),
    ("PACK-002", "WH-CHN", 800),
    ("PACK-003", "WH-PUN", 60),
    ("POWER-001", "WH-DEL", 90),
    ("POWER-002", "WH-MUM", 110),
    ("SAFE-001", "WH-BLR", 130),
    ("SAFE-002", "WH-CHN", 75),
    ("CLEAN-001", "WH-PUN", 50),
]


def _seed_roles(session: Session) -> dict[RoleName, Role]:
    roles: dict[RoleName, Role] = {}
    for name, description in ROLE_DEFINITIONS:
        role = session.scalar(select(Role).where(Role.name == name.value))
        if role is None:
            role = Role(name=name.value, description=description)
            session.add(role)
            session.flush()
            logger.info("seeded role", extra={"event": f"role:{name.value}"})
        roles[name] = role
    return roles


def _seed_users(session: Session, roles: dict[RoleName, Role]) -> None:
    for email, full_name, role_name, password in USER_DEFINITIONS:
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password(password),
                is_active=True,
            )
            session.add(user)
            session.flush()
            session.add(UserRole(user_id=user.id, role_id=roles[role_name].id))
            logger.info("seeded user", extra={"event": f"user:{email}"})


def _seed_warehouses(session: Session) -> dict[str, Warehouse]:
    warehouses: dict[str, Warehouse] = {}
    for code, name, city, country in WAREHOUSE_DEFINITIONS:
        warehouse = session.scalar(select(Warehouse).where(Warehouse.code == code))
        if warehouse is None:
            warehouse = Warehouse(code=code, name=name, city=city, country=country)
            session.add(warehouse)
            session.flush()
            logger.info("seeded warehouse", extra={"event": f"warehouse:{code}"})
        warehouses[code] = warehouse
    return warehouses


def _seed_products(session: Session) -> dict[str, Product]:
    products: dict[str, Product] = {}
    for sku, name, price, uom, threshold, description in PRODUCT_DEFINITIONS:
        product = session.scalar(select(Product).where(Product.sku == sku))
        if product is None:
            product = Product(
                sku=sku,
                name=name,
                description=description,
                unit_price=Decimal(price),
                unit_of_measure=uom,
                low_stock_threshold=threshold,
                is_active=True,
            )
            session.add(product)
            session.flush()
            logger.info("seeded product", extra={"event": f"product:{sku}"})
        products[sku] = product
    return products


def _seed_stock(
    session: Session,
    products: dict[str, Product],
    warehouses: dict[str, Warehouse],
) -> None:
    inventory = InventoryRepository(session)
    service = InventoryService(session)
    for sku, code, quantity in INITIAL_STOCK:
        product = products[sku]
        warehouse = warehouses[code]
        existing = inventory.list_movements(
            product_id=product.id, warehouse_id=warehouse.id, page_size=1
        )
        if existing.total == 0:
            service.receive_stock(
                product_id=product.id,
                warehouse_id=warehouse.id,
                quantity=quantity,
                reason="Initial seed stock",
            )
            logger.info(
                "seeded stock", extra={"event": f"stock:{sku}@{code}={quantity}"}
            )


def seed(session: Session) -> None:
    """Populate development data. Idempotent."""
    roles = _seed_roles(session)
    _seed_users(session, roles)
    warehouses = _seed_warehouses(session)
    products = _seed_products(session)
    _seed_stock(session, products, warehouses)
    session.commit()


def main() -> None:
    configure_logging()
    with SessionLocal() as session:
        seed(session)
    logger.info("seed complete", extra={"event": "seed:complete"})


if __name__ == "__main__":
    main()
