"""User management service (admin operations)."""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.security import hash_password
from app.models.enums import RoleName
from app.models.user import Role, User, UserRole
from app.repositories.audit import AuditRepository
from app.repositories.common import Page
from app.repositories.users import RoleRepository, UserRepository


class UserService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.roles = RoleRepository(session)
        self.audit = AuditRepository(session)

    def get_or_raise(self, user_id: int) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User {user_id} not found")
        return user

    def list_users(
        self, *, q: str | None = None, is_active: bool | None = None, **page_kwargs: object
    ) -> Page:
        return self.users.list(q=q, is_active=is_active, **page_kwargs)  # type: ignore[arg-type]

    def _resolve_roles(self, names: list[RoleName]) -> list[Role]:
        resolved = self.roles.get_by_names([name.value for name in names])
        found = {role.name for role in resolved}
        missing = [name.value for name in names if name.value not in found]
        if missing:
            raise ValidationError(
                "Unknown role(s)", details=[{"roles": missing}]
            )
        return resolved

    def create_user(
        self,
        *,
        email: str,
        full_name: str,
        password: str,
        roles: list[RoleName],
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> User:
        if self.users.get_by_email(email) is not None:
            raise ConflictError(f"A user with email {email} already exists")
        role_rows = self._resolve_roles(roles)

        user = User(
            email=email.strip().lower(),
            full_name=full_name.strip(),
            password_hash=hash_password(password),
            is_active=True,
        )
        try:
            self.users.add(user)
            for role in role_rows:
                self.session.add(UserRole(user_id=user.id, role_id=role.id))
            self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("User could not be created due to a conflict") from exc

        self.audit.add(
            action="USER_CREATED",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=actor_user_id,
            metadata={"email": user.email, "roles": [r.name for r in role_rows]},
            request_id=request_id,
        )
        self.session.flush()
        return user

    def update_user(
        self,
        user_id: int,
        *,
        full_name: str | None = None,
        is_active: bool | None = None,
        roles: list[RoleName] | None = None,
        actor_user_id: int | None = None,
        request_id: str | None = None,
    ) -> User:
        user = self.get_or_raise(user_id)

        if full_name is not None:
            user.full_name = full_name.strip()
        if is_active is not None:
            user.is_active = is_active
        if roles is not None:
            role_rows = self._resolve_roles(roles)
            user.roles = role_rows

        self.audit.add(
            action="USER_UPDATED",
            entity_type="user",
            entity_id=user.id,
            actor_user_id=actor_user_id,
            metadata={"roles": [r.name for r in user.roles]},
            request_id=request_id,
        )
        self.session.flush()
        return user
