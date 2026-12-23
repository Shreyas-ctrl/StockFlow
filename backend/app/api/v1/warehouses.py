"""Warehouse endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.common import page_payload
from app.db.session import get_db
from app.dependencies.auth import get_current_user, require_roles
from app.dependencies.pagination import PaginationParams, get_pagination
from app.models.enums import RoleName
from app.models.user import User
from app.schemas.catalog import WarehouseCreate, WarehouseOut, WarehouseUpdate
from app.schemas.common import Page
from app.services.catalog import CatalogService

router = APIRouter(prefix="/warehouses", tags=["warehouses"])

_manager = require_roles(RoleName.INVENTORY_MANAGER)


@router.get("", response_model=Page[WarehouseOut])
def list_warehouses(
    q: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort: str | None = Query(default=None),
    order: str = Query(default="asc"),
    pagination: PaginationParams = Depends(get_pagination),
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    page = CatalogService(session).list_warehouses(
        q=q,
        is_active=is_active,
        sort=sort,
        order=order,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return page_payload(page, [WarehouseOut.model_validate(w) for w in page.items])


@router.post("", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED)
def create_warehouse(
    payload: WarehouseCreate,
    session: Session = Depends(get_db),
    actor: User = Depends(_manager),
) -> WarehouseOut:
    warehouse = CatalogService(session).create_warehouse(
        code=payload.code,
        name=payload.name,
        address_line=payload.address_line,
        city=payload.city,
        country=payload.country,
        actor_user_id=actor.id,
    )
    return WarehouseOut.model_validate(warehouse)


@router.get("/{warehouse_id}", response_model=WarehouseOut)
def get_warehouse(
    warehouse_id: int,
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> WarehouseOut:
    warehouse = CatalogService(session).get_warehouse_or_raise(warehouse_id)
    return WarehouseOut.model_validate(warehouse)


@router.patch("/{warehouse_id}", response_model=WarehouseOut)
def update_warehouse(
    warehouse_id: int,
    payload: WarehouseUpdate,
    session: Session = Depends(get_db),
    actor: User = Depends(_manager),
) -> WarehouseOut:
    warehouse = CatalogService(session).update_warehouse(
        warehouse_id,
        name=payload.name,
        address_line=payload.address_line,
        city=payload.city,
        country=payload.country,
        is_active=payload.is_active,
        actor_user_id=actor.id,
    )
    return WarehouseOut.model_validate(warehouse)
