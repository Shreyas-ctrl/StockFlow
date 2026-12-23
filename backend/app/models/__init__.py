"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.audit import AuditEvent
from app.models.catalog import Product, Warehouse
from app.models.enums import (
    MovementType,
    OrderStatus,
    ReferenceType,
    ReservationStatus,
    RoleName,
)
from app.models.inventory import InventoryBalance, InventoryMovement
from app.models.order import (
    Order,
    OrderItem,
    OrderStatusHistory,
    StockReservation,
)
from app.models.user import Role, User, UserRole

__all__ = [
    "AuditEvent",
    "InventoryBalance",
    "InventoryMovement",
    "MovementType",
    "Order",
    "OrderItem",
    "OrderStatus",
    "OrderStatusHistory",
    "Product",
    "ReferenceType",
    "ReservationStatus",
    "Role",
    "RoleName",
    "StockReservation",
    "User",
    "UserRole",
    "Warehouse",
]
