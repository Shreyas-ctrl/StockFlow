"""Order data access."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.order import Order, OrderStatusHistory
from app.repositories.common import Page, apply_order, paginate, sort_column

_ORDER_SORT = {
    "id": Order.id,
    "order_number": Order.order_number,
    "status": Order.status,
    "customer_name": Order.customer_name,
    "created_at": Order.created_at,
}


class OrderRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, order_id: int, *, for_update: bool = False) -> Order | None:
        stmt = select(Order).where(Order.id == order_id)
        if for_update:
            # Lock the order row so concurrent transitions on the same order serialize.
            stmt = stmt.with_for_update(of=Order)
        return self.session.scalars(stmt).one_or_none()

    def get_by_idempotency_key(self, key: str) -> Order | None:
        return self.session.scalar(select(Order).where(Order.idempotency_key == key))

    def get_by_order_number(self, order_number: str) -> Order | None:
        return self.session.scalar(select(Order).where(Order.order_number == order_number))

    def list(
        self,
        *,
        status: str | None = None,
        customer: str | None = None,
        q: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        sort: str | None = None,
        order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> Page:
        stmt = select(Order)
        if status is not None:
            stmt = stmt.where(Order.status == status)
        if customer:
            stmt = stmt.where(Order.customer_name.ilike(f"%{customer}%"))
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(
                or_(Order.order_number.ilike(pattern), Order.customer_name.ilike(pattern))
            )
        if created_from is not None:
            stmt = stmt.where(Order.created_at >= created_from)
        if created_to is not None:
            stmt = stmt.where(Order.created_at <= created_to)
        stmt = apply_order(stmt, sort_column(Order, sort, _ORDER_SORT, "created_at"), order)
        return paginate(self.session, stmt, page=page, page_size=page_size)

    def add(self, order: Order) -> Order:
        self.session.add(order)
        return order

    def add_history(
        self,
        *,
        order: Order,
        from_status: str | None,
        to_status: str,
        changed_by: int | None = None,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> OrderStatusHistory:
        entry = OrderStatusHistory(
            from_status=from_status,
            to_status=to_status,
            changed_by=changed_by,
            reason=reason,
            request_id=request_id,
        )
        # Append through the relationship so an eagerly-loaded collection stays in sync.
        order.history.append(entry)
        self.session.flush()
        return entry
