"""Order service: the order state machine and its inventory side effects.

Lifecycle::

    DRAFT --place--> PLACED --reserve--> RESERVED --fulfill--> FULFILLED
      \\               \\                   \\
       +---------------+--------------------+---- cancel ---> CANCELLED

Design notes
------------
* ``place`` moves DRAFT -> PLACED and then *attempts* reservation. If stock is
  insufficient, the reservation is undone via a SAVEPOINT (``begin_nested``) so the
  order stays ``PLACED`` and a ``RESERVATION_FAILED`` history row is recorded. The
  caller can retry with ``reserve`` or ``cancel``.
* ``reserve``/``cancel``/``fulfill`` are single transactions: any failure rolls the
  whole operation back, leaving no partial order or inventory changes.
* Every accepted transition appends an ``order_status_history`` row and an
  ``audit_events`` row; stock transitions also append ledger movements.
* The order row is locked with ``SELECT ... FOR UPDATE`` so two concurrent
  transitions on the same order cannot both succeed (e.g. no double fulfilment).
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictError,
    InsufficientStockError,
    InvalidStateTransitionError,
    NotFoundError,
    ValidationError,
)
from app.models.catalog import Product
from app.models.enums import OrderStatus, ReservationStatus
from app.models.order import Order, OrderItem, StockReservation
from app.repositories.audit import AuditRepository
from app.repositories.catalog import ProductRepository, WarehouseRepository
from app.repositories.orders import OrderRepository
from app.services.inventory import InventoryService, StockLine

_MONEY = Decimal("0.01")

ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.DRAFT: {OrderStatus.PLACED, OrderStatus.CANCELLED},
    OrderStatus.PLACED: {OrderStatus.RESERVED, OrderStatus.CANCELLED},
    OrderStatus.RESERVED: {OrderStatus.FULFILLED, OrderStatus.CANCELLED},
    OrderStatus.FULFILLED: set(),
    OrderStatus.CANCELLED: set(),
}


@dataclass(frozen=True)
class OrderItemInput:
    product_id: int
    warehouse_id: int
    quantity: int
    unit_price: Decimal | None = None


@dataclass
class PlaceResult:
    order: Order
    reservation_failed: bool = False
    failure_details: list[dict] = field(default_factory=list)


class OrderService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.orders = OrderRepository(session)
        self.products = ProductRepository(session)
        self.warehouses = WarehouseRepository(session)
        self.inventory = InventoryService(session)
        self.audit = AuditRepository(session)

    # ---- reads ------------------------------------------------------------
    def get_order_or_raise(self, order_id: int) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            raise NotFoundError(f"Order {order_id} not found")
        return order

    # ---- creation ---------------------------------------------------------
    def create_order(
        self,
        *,
        customer_name: str,
        items: Sequence[OrderItemInput],
        customer_email: str | None = None,
        notes: str | None = None,
        idempotency_key: str | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> tuple[Order, bool]:
        """Create a DRAFT order. Returns ``(order, replayed)``.

        ``replayed`` is True when an existing order was returned for a repeated
        idempotency key, so callers can answer reproducibly without creating duplicates.
        """
        if not customer_name or not customer_name.strip():
            raise ValidationError(
                "customer_name is required",
                details=[{"field": "customer_name", "message": "must not be empty"}],
            )
        if not items:
            raise ValidationError(
                "an order must contain at least one item",
                details=[{"field": "items", "message": "must not be empty"}],
            )

        if idempotency_key:
            existing = self.orders.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing, True

        prepared = self._prepare_items(items)

        order = Order(
            order_number=self._generate_order_number(),
            customer_name=customer_name.strip(),
            customer_email=customer_email,
            notes=notes,
            status=OrderStatus.DRAFT.value,
            idempotency_key=idempotency_key,
            created_by=actor_user_id,
            total_amount=sum((entry[4] for entry in prepared), Decimal("0.00")),
        )
        order.items = [
            OrderItem(
                product_id=product.id,
                warehouse_id=warehouse_id,
                quantity=quantity,
                unit_price=unit_price,
                line_total=line_total,
            )
            for product, warehouse_id, unit_price, quantity, line_total in prepared
        ]

        try:
            with self.session.begin_nested():
                self.session.add(order)
                self.session.flush()
        except IntegrityError as exc:
            if idempotency_key:
                existing = self.orders.get_by_idempotency_key(idempotency_key)
                if existing is not None:
                    return existing, True
            raise ConflictError("Order could not be created due to a conflict") from exc

        self.orders.add_history(
            order=order,
            from_status=None,
            to_status=OrderStatus.DRAFT.value,
            changed_by=actor_user_id,
            request_id=request_id,
        )
        self.audit.add(
            action="ORDER_CREATED",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=actor_user_id,
            metadata={"order_number": order.order_number, "items": len(order.items)},
            request_id=request_id,
        )
        self.session.flush()
        return order, False

    # ---- transitions ------------------------------------------------------
    def place_order(
        self,
        order_id: int,
        *,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> PlaceResult:
        order = self._lock_order_or_raise(order_id)
        self._assert_transition(order.status, OrderStatus.PLACED)

        self._transition(order, OrderStatus.PLACED, actor_user_id, request_id)
        order.placed_at = datetime.now(UTC)
        self.session.flush()

        try:
            with self.session.begin_nested():
                self._apply_reservation(order, actor_user_id, request_id)
        except InsufficientStockError as exc:
            # SAVEPOINT rolled back the reservation attempt; the order stays PLACED.
            self.orders.add_history(
                order=order,
                from_status=OrderStatus.PLACED.value,
                to_status=OrderStatus.PLACED.value,
                changed_by=actor_user_id,
                reason=f"RESERVATION_FAILED: {exc.message}",
                request_id=request_id,
            )
            self.session.flush()
            return PlaceResult(order=order, reservation_failed=True, failure_details=exc.details)

        order.reserved_at = datetime.now(UTC)
        self._transition(order, OrderStatus.RESERVED, actor_user_id, request_id)
        self.audit.add(
            action="ORDER_RESERVED",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.session.flush()
        return PlaceResult(order=order)

    def reserve_order(
        self,
        order_id: int,
        *,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> Order:
        order = self._lock_order_or_raise(order_id)
        self._assert_transition(order.status, OrderStatus.RESERVED)

        self._apply_reservation(order, actor_user_id, request_id)
        order.reserved_at = datetime.now(UTC)
        self._transition(order, OrderStatus.RESERVED, actor_user_id, request_id)
        self.audit.add(
            action="ORDER_RESERVED",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.session.flush()
        return order

    def cancel_order(
        self,
        order_id: int,
        *,
        reason: str | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> Order:
        order = self._lock_order_or_raise(order_id)
        self._assert_transition(order.status, OrderStatus.CANCELLED)

        if order.status == OrderStatus.RESERVED.value:
            self._apply_release(order, actor_user_id, request_id)

        order.cancelled_at = datetime.now(UTC)
        self._transition(order, OrderStatus.CANCELLED, actor_user_id, request_id, reason=reason)
        self.audit.add(
            action="ORDER_CANCELLED",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=actor_user_id,
            metadata={"reason": reason},
            request_id=request_id,
        )
        self.session.flush()
        return order

    def fulfill_order(
        self,
        order_id: int,
        *,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> Order:
        order = self._lock_order_or_raise(order_id)
        self._assert_transition(order.status, OrderStatus.FULFILLED)

        self._apply_fulfillment(order, actor_user_id, request_id)
        order.fulfilled_at = datetime.now(UTC)
        self._transition(order, OrderStatus.FULFILLED, actor_user_id, request_id)
        self.audit.add(
            action="ORDER_FULFILLED",
            entity_type="order",
            entity_id=order.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        self.session.flush()
        return order

    # ---- internals --------------------------------------------------------
    def _lock_order_or_raise(self, order_id: int) -> Order:
        order = self.orders.get(order_id, for_update=True)
        if order is None:
            raise NotFoundError(f"Order {order_id} not found")
        return order

    @staticmethod
    def _assert_transition(current: str, target: OrderStatus) -> None:
        current_status = OrderStatus(current)
        if target not in ALLOWED_TRANSITIONS[current_status]:
            raise InvalidStateTransitionError(
                f"Order cannot transition from {current_status.value} to {target.value}",
                details=[
                    {
                        "from": current_status.value,
                        "to": target.value,
                        "allowed": sorted(s.value for s in ALLOWED_TRANSITIONS[current_status]),
                    }
                ],
            )

    def _transition(
        self,
        order: Order,
        target: OrderStatus,
        actor_user_id: int | None,
        request_id: str | None,
        *,
        reason: str | None = None,
    ) -> None:
        previous = order.status
        order.status = target.value
        self.orders.add_history(
            order=order,
            from_status=previous,
            to_status=target.value,
            changed_by=actor_user_id,
            reason=reason,
            request_id=request_id,
        )

    def _apply_reservation(
        self, order: Order, actor_user_id: int | None, request_id: str | None
    ) -> None:
        lines = [
            StockLine(
                product_id=item.product_id,
                warehouse_id=item.warehouse_id,
                quantity=item.quantity,
                order_item_id=item.id,
            )
            for item in order.items
        ]
        self.inventory.reserve(
            lines, reference_id=order.id, actor_user_id=actor_user_id, request_id=request_id
        )
        for item in order.items:
            if item.reservation is None:
                item.reservation = StockReservation(
                    order_item_id=item.id,
                    product_id=item.product_id,
                    warehouse_id=item.warehouse_id,
                    quantity=item.quantity,
                    status=ReservationStatus.ACTIVE.value,
                )
        self.session.flush()

    def _apply_release(
        self, order: Order, actor_user_id: int | None, request_id: str | None
    ) -> None:
        active = self._active_reservation_items(order)
        if active:
            self.inventory.release(
                [
                    StockLine(
                        product_id=item.product_id,
                        warehouse_id=item.warehouse_id,
                        quantity=item.quantity,
                        order_item_id=item.id,
                    )
                    for item in active
                ],
                reference_id=order.id,
                actor_user_id=actor_user_id,
                request_id=request_id,
            )
        now = datetime.now(UTC)
        for item in active:
            assert item.reservation is not None
            item.reservation.status = ReservationStatus.RELEASED.value
            item.reservation.released_at = now
        self.session.flush()

    def _apply_fulfillment(
        self, order: Order, actor_user_id: int | None, request_id: str | None
    ) -> None:
        active = self._active_reservation_items(order)
        if not active:
            raise InvalidStateTransitionError(
                "Order has no active reservations to fulfil",
                details=[{"order_id": order.id, "status": order.status}],
            )
        self.inventory.fulfill(
            [
                StockLine(
                    product_id=item.product_id,
                    warehouse_id=item.warehouse_id,
                    quantity=item.quantity,
                    order_item_id=item.id,
                )
                for item in active
            ],
            reference_id=order.id,
            actor_user_id=actor_user_id,
            request_id=request_id,
        )
        now = datetime.now(UTC)
        for item in active:
            assert item.reservation is not None
            item.reservation.status = ReservationStatus.FULFILLED.value
            item.reservation.fulfilled_at = now
        self.session.flush()

    @staticmethod
    def _active_reservation_items(order: Order) -> list[OrderItem]:
        return [
            item
            for item in order.items
            if item.reservation is not None
            and item.reservation.status == ReservationStatus.ACTIVE.value
        ]

    def _prepare_items(
        self, items: Sequence[OrderItemInput]
    ) -> list[tuple[Product, int, Decimal, int, Decimal]]:
        seen: set[tuple[int, int]] = set()
        prepared: list[tuple[Product, int, Decimal, int, Decimal]] = []
        for index, item in enumerate(items):
            if item.quantity is None or item.quantity <= 0:
                raise ValidationError(
                    "item quantity must be a positive integer",
                    details=[{"field": f"items[{index}].quantity", "message": "must be > 0"}],
                )
            key = (item.product_id, item.warehouse_id)
            if key in seen:
                raise ValidationError(
                    "duplicate (product, warehouse) order lines are not allowed",
                    details=[{"field": f"items[{index}]", "message": "duplicate line"}],
                )
            seen.add(key)

            product = self.products.get(item.product_id)
            if product is None:
                raise NotFoundError(f"Product {item.product_id} not found")
            if not product.is_active:
                raise ValidationError(f"Product {item.product_id} is inactive")
            if self.warehouses.get(item.warehouse_id) is None:
                raise NotFoundError(f"Warehouse {item.warehouse_id} not found")

            unit_price = (item.unit_price if item.unit_price is not None else product.unit_price)
            unit_price = Decimal(unit_price).quantize(_MONEY)
            line_total = (unit_price * item.quantity).quantize(_MONEY)
            prepared.append((product, item.warehouse_id, unit_price, item.quantity, line_total))
        return prepared

    @staticmethod
    def _generate_order_number() -> str:
        year = datetime.now(UTC).year
        return f"SO-{year}-{secrets.token_hex(3).upper()}"
