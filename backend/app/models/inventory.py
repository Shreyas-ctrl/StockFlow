"""Inventory balances (mutable state) and movements (immutable ledger)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.catalog import Product, Warehouse
from app.models.enums import MovementType, sql_in
from app.models.mixins import TimestampMixin


class InventoryBalance(Base, TimestampMixin):
    """Current stock position for a (product, warehouse) pair.

    This row is the single source of truth for stock and the target of all
    row-level locking during inventory mutations.
    """

    __tablename__ = "inventory_balances"
    __table_args__ = (
        UniqueConstraint(
            "product_id", "warehouse_id", name="uq_inventory_balances_product_warehouse"
        ),
        CheckConstraint("quantity_on_hand >= 0", name="on_hand_non_negative"),
        CheckConstraint("quantity_reserved >= 0", name="reserved_non_negative"),
        CheckConstraint("quantity_reserved <= quantity_on_hand", name="reserved_le_on_hand"),
        Index("ix_inventory_balances_warehouse_id", "warehouse_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    quantity_on_hand: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    quantity_reserved: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )

    # Loaded with a separate SELECT so `FOR UPDATE` locks only the balance row.
    product: Mapped[Product] = relationship(lazy="selectin")
    warehouse: Mapped[Warehouse] = relationship(lazy="selectin")

    @property
    def quantity_available(self) -> int:
        return self.quantity_on_hand - self.quantity_reserved


class InventoryMovement(Base):
    """Append-only ledger of every stock change.

    Rows are never updated or deleted. `on_hand_after` / `reserved_after` are
    snapshots captured while the balance row was locked.
    """

    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(
            f"movement_type IN ({sql_in(MovementType)})", name="valid_movement_type"
        ),
        CheckConstraint(
            "quantity_delta_on_hand <> 0 OR quantity_delta_reserved <> 0",
            name="changes_something",
        ),
        Index(
            "ix_inventory_movements_product_warehouse_created",
            "product_id",
            "warehouse_id",
            "created_at",
        ),
        Index("ix_inventory_movements_reference", "reference_type", "reference_id"),
        Index("ix_inventory_movements_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    movement_type: Mapped[str] = mapped_column(String(20), nullable=False)
    quantity_delta_on_hand: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_delta_reserved: Mapped[int] = mapped_column(Integer, nullable=False)
    on_hand_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(30))
    reference_id: Mapped[int | None] = mapped_column(BigInteger)
    order_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("order_items.id", ondelete="SET NULL")
    )
    reason: Mapped[str | None] = mapped_column(String(255))
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
