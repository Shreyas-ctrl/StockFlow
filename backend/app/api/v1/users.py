"""User and role management endpoints (administrator only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.common import page_payload
from app.db.session import get_db
from app.dependencies.auth import require_roles
from app.dependencies.pagination import PaginationParams, get_pagination
from app.models.enums import RoleName
from app.models.user import User
from app.repositories.users import RoleRepository
from app.schemas.common import Page
from app.schemas.users import RoleOut, UserCreate, UserDetail, UserUpdate
from app.services.users import UserService

router = APIRouter(tags=["users"])

_admin_only = require_roles(RoleName.ADMINISTRATOR)


@router.get("/users", response_model=Page[UserDetail])
def list_users(
    q: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort: str | None = Query(default=None),
    order: str = Query(default="desc"),
    pagination: PaginationParams = Depends(get_pagination),
    session: Session = Depends(get_db),
    _: User = Depends(_admin_only),
) -> dict:
    page = UserService(session).list_users(
        q=q,
        is_active=is_active,
        sort=sort,
        order=order,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return page_payload(page, [UserDetail.model_validate(u) for u in page.items])


@router.post("/users", response_model=UserDetail, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    session: Session = Depends(get_db),
    actor: User = Depends(_admin_only),
) -> UserDetail:
    user = UserService(session).create_user(
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        roles=payload.roles,
        actor_user_id=actor.id,
    )
    return UserDetail.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserDetail)
def update_user(
    user_id: int,
    payload: UserUpdate,
    session: Session = Depends(get_db),
    actor: User = Depends(_admin_only),
) -> UserDetail:
    user = UserService(session).update_user(
        user_id,
        full_name=payload.full_name,
        is_active=payload.is_active,
        roles=payload.roles,
        actor_user_id=actor.id,
    )
    return UserDetail.model_validate(user)


@router.get("/roles", response_model=list[RoleOut])
def list_roles(
    session: Session = Depends(get_db),
    _: User = Depends(_admin_only),
) -> list[RoleOut]:
    return [RoleOut.model_validate(role) for role in RoleRepository(session).list_all()]
