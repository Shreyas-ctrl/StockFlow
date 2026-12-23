"""Product endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.common import page_payload
from app.db.session import get_db
from app.dependencies.auth import get_current_user, require_roles
from app.dependencies.pagination import PaginationParams, get_pagination
from app.models.enums import RoleName
from app.models.user import User
from app.schemas.catalog import ProductCreate, ProductOut, ProductUpdate
from app.schemas.common import Page
from app.services.catalog import CatalogService

router = APIRouter(prefix="/products", tags=["products"])

_manager = require_roles(RoleName.INVENTORY_MANAGER)


@router.get("", response_model=Page[ProductOut])
def list_products(
    q: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort: str | None = Query(default=None),
    order: str = Query(default="desc"),
    pagination: PaginationParams = Depends(get_pagination),
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    page = CatalogService(session).list_products(
        q=q,
        is_active=is_active,
        sort=sort,
        order=order,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return page_payload(page, [ProductOut.model_validate(p) for p in page.items])


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    session: Session = Depends(get_db),
    actor: User = Depends(_manager),
) -> ProductOut:
    product = CatalogService(session).create_product(
        sku=payload.sku,
        name=payload.name,
        description=payload.description,
        unit_price=payload.unit_price,
        unit_of_measure=payload.unit_of_measure,
        low_stock_threshold=payload.low_stock_threshold,
        actor_user_id=actor.id,
    )
    return ProductOut.model_validate(product)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(
    product_id: int,
    session: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ProductOut:
    product = CatalogService(session).get_product_or_raise(product_id)
    return ProductOut.model_validate(product)


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    session: Session = Depends(get_db),
    actor: User = Depends(_manager),
) -> ProductOut:
    product = CatalogService(session).update_product(
        product_id,
        name=payload.name,
        description=payload.description,
        unit_price=payload.unit_price,
        unit_of_measure=payload.unit_of_measure,
        low_stock_threshold=payload.low_stock_threshold,
        is_active=payload.is_active,
        actor_user_id=actor.id,
    )
    return ProductOut.model_validate(product)
