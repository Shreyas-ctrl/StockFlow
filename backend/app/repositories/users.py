"""User and role data access."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.user import Role, User
from app.repositories.common import Page, apply_order, paginate, sort_column

_USER_SORT = {
    "id": User.id,
    "email": User.email,
    "full_name": User.full_name,
    "created_at": User.created_at,
}


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, user_id: int) -> User | None:
        return self.session.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(func.lower(User.email) == email.strip().lower())
        return self.session.scalar(stmt)

    def list(
        self,
        *,
        q: str | None = None,
        is_active: bool | None = None,
        sort: str | None = None,
        order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> Page:
        stmt = select(User)
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(
                or_(User.email.ilike(pattern), User.full_name.ilike(pattern))
            )
        if is_active is not None:
            stmt = stmt.where(User.is_active.is_(is_active))
        stmt = apply_order(stmt, sort_column(User, sort, _USER_SORT, "created_at"), order)
        return paginate(self.session, stmt, page=page, page_size=page_size)

    def add(self, user: User) -> User:
        self.session.add(user)
        self.session.flush()
        return user


class RoleRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_all(self) -> list[Role]:
        return list(self.session.scalars(select(Role).order_by(Role.name)).all())

    def get_by_name(self, name: str) -> Role | None:
        return self.session.scalar(select(Role).where(Role.name == name))

    def get_by_names(self, names: list[str]) -> list[Role]:
        if not names:
            return []
        return list(self.session.scalars(select(Role).where(Role.name.in_(names))).all())
