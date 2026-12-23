"""Inventory endpoints: balances, receipts, adjustments, movements."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.common import page_payload
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.dependencies.auth import get_current_user, require_roles
from app.dependencies.pagination import PaginationParams, get_pagination
from app.models.enums import MovementType, RoleName
from app.models.user import User
from app.repositories.inventory import InventoryRepository
from app.schemas.common import Page
from app.schemas.inventory import (
    AdjustmentRequest,
    BalanceOut,
    MovementOut,
    ReceiptRequest,
    StockOperationResponse,
)
from app.services.inventory import InventoryService

router = APIRouter(prefix="/inventory", tags=["inventory"])

_manager = require_roles(RoleName.INVENTORY_MANAGER)


@router.get("/balances", response_model=Page[BalanceOut])
def list_balances(
    product_id: int | None = Query(default=None),
    warehouse_id: int | None = Query(default=None),
    low_stock: bool | None = Query(default=None),
    pagination: PaginationParams = Depends(get_pagination),
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    page = InventoryRepository(session).list_balances(
        product_id=product_id,
        warehouse_id=warehouse_id,
        low_stock=low_stock,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return page_payload(page, [BalanceOut.model_validate(b) for b in page.items])


@router.get("/balances/{product_id}/{warehouse_id}", response_model=BalanceOut)
def get_balance(
    product_id: int,
    warehouse_id: int,
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> BalanceOut:
    balance = InventoryService(session).get_balance_or_raise(product_id, warehouse_id)
    return BalanceOut.model_validate(balance)


@router.post(
    "/receipts", response_model=StockOperationResponse, status_code=status.HTTP_201_CREATED
)
def receive_stock(
    payload: ReceiptRequest,
    session: Session = Depends(get_db),
    actor: User = Depends(_manager),
) -> StockOperationResponse:
    result = InventoryService(session).receive_stock(
        product_id=payload.product_id,
        warehouse_id=payload.warehouse_id,
        quantity=payload.quantity,
        reason=payload.reason,
        actor_user_id=actor.id,
    )
    return StockOperationResponse(
        balance=BalanceOut.model_validate(result.balance),
        movement=MovementOut.model_validate(result.movement),
    )


@router.post(
    "/adjustments", response_model=StockOperationResponse, status_code=status.HTTP_201_CREATED
)
def adjust_stock(
    payload: AdjustmentRequest,
    session: Session = Depends(get_db),
    actor: User = Depends(_manager),
) -> StockOperationResponse:
    result = InventoryService(session).adjust_stock(
        product_id=payload.product_id,
        warehouse_id=payload.warehouse_id,
        quantity_delta=payload.quantity_delta,
        reason=payload.reason,
        actor_user_id=actor.id,
    )
    return StockOperationResponse(
        balance=BalanceOut.model_validate(result.balance),
        movement=MovementOut.model_validate(result.movement),
    )


@router.get("/movements", response_model=Page[MovementOut])
def list_movements(
    product_id: int | None = Query(default=None),
    warehouse_id: int | None = Query(default=None),
    movement_type: MovementType | None = Query(default=None),
    reference_type: str | None = Query(default=None),
    reference_id: int | None = Query(default=None),
    sort: str | None = Query(default=None),
    order: str = Query(default="desc"),
    pagination: PaginationParams = Depends(get_pagination),
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    page = InventoryRepository(session).list_movements(
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type=movement_type.value if movement_type else None,
        reference_type=reference_type,
        reference_id=reference_id,
        sort=sort,
        order=order,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return page_payload(page, [MovementOut.model_validate(m) for m in page.items])


@router.get("/movements/{movement_id}", response_model=MovementOut)
def get_movement(
    movement_id: int,
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> MovementOut:
    movement = InventoryRepository(session).get_movement(movement_id)
    if movement is None:
        raise NotFoundError(f"Movement {movement_id} not found")
    return MovementOut.model_validate(movement)
