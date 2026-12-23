"""Order endpoints and lifecycle actions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.common import page_payload
from app.core.exceptions import InsufficientStockError
from app.db.session import get_db
from app.dependencies.auth import get_current_user, require_roles
from app.dependencies.pagination import PaginationParams, get_pagination
from app.models.enums import RoleName
from app.models.user import User
from app.repositories.orders import OrderRepository
from app.schemas.common import Page
from app.schemas.orders import CancelRequest, OrderCreate, OrderOut
from app.services.orders import OrderItemInput, OrderService

router = APIRouter(prefix="/orders", tags=["orders"])

_operator = require_roles(RoleName.ORDER_OPERATOR)
_fulfiller = require_roles(RoleName.ORDER_OPERATOR, RoleName.INVENTORY_MANAGER)


@router.get("", response_model=Page[OrderOut])
def list_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    customer: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort: str | None = Query(default=None),
    order: str = Query(default="desc"),
    pagination: PaginationParams = Depends(get_pagination),
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    page = OrderRepository(session).list(
        status=status_filter,
        customer=customer,
        q=q,
        sort=sort,
        order=order,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return page_payload(page, [OrderOut.model_validate(o) for o in page.items])


@router.post("", response_model=OrderOut)
def create_order(
    payload: OrderCreate,
    response: Response,
    session: Session = Depends(get_db),
    actor: User = Depends(_operator),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> OrderOut:
    items = [
        OrderItemInput(
            product_id=item.product_id,
            warehouse_id=item.warehouse_id,
            quantity=item.quantity,
            unit_price=item.unit_price,
        )
        for item in payload.items
    ]
    order, replayed = OrderService(session).create_order(
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        notes=payload.notes,
        items=items,
        idempotency_key=idempotency_key,
        actor_user_id=actor.id,
    )
    response.status_code = status.HTTP_200_OK if replayed else status.HTTP_201_CREATED
    return OrderOut.model_validate(order)


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: int,
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> OrderOut:
    order = OrderService(session).get_order_or_raise(order_id)
    return OrderOut.model_validate(order)


@router.post("/{order_id}/place", response_model=OrderOut)
def place_order(
    order_id: int,
    session: Session = Depends(get_db),
    actor: User = Depends(_operator),
) -> OrderOut:
    result = OrderService(session).place_order(order_id, actor_user_id=actor.id)
    if result.reservation_failed:
        # Persist the DRAFT->PLACED transition before reporting the reservation failure,
        # so the order is genuinely left in PLACED and can be retried.
        session.commit()
        raise InsufficientStockError(
            "Insufficient available stock to reserve", details=result.failure_details
        )
    return OrderOut.model_validate(result.order)


@router.post("/{order_id}/reserve", response_model=OrderOut)
def reserve_order(
    order_id: int,
    session: Session = Depends(get_db),
    actor: User = Depends(_operator),
) -> OrderOut:
    order = OrderService(session).reserve_order(order_id, actor_user_id=actor.id)
    return OrderOut.model_validate(order)


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: int,
    payload: CancelRequest | None = None,
    session: Session = Depends(get_db),
    actor: User = Depends(_operator),
) -> OrderOut:
    reason = payload.reason if payload else None
    order = OrderService(session).cancel_order(order_id, reason=reason, actor_user_id=actor.id)
    return OrderOut.model_validate(order)


@router.post("/{order_id}/fulfill", response_model=OrderOut)
def fulfill_order(
    order_id: int,
    session: Session = Depends(get_db),
    actor: User = Depends(_fulfiller),
) -> OrderOut:
    order = OrderService(session).fulfill_order(order_id, actor_user_id=actor.id)
    return OrderOut.model_validate(order)
