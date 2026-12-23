"""Authentication and role-based authorization dependencies."""

from __future__ import annotations

from collections.abc import Callable

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.logging import user_id_ctx
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.enums import RoleName
from app.models.user import User
from app.repositories.users import UserRepository

# `auto_error=False` lets us raise our own uniform error instead of FastAPI's default.
_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Missing bearer token")
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid or expired token") from exc

    subject = payload.get("sub")
    if subject is None:
        raise AuthenticationError("Invalid token payload")

    user = UserRepository(session).get(int(subject))
    if user is None:
        raise AuthenticationError("User no longer exists")
    if not user.is_active:
        raise AuthenticationError("User account is inactive")

    user_id_ctx.set(user.id)
    return user


def has_role(user: User, *roles: RoleName) -> bool:
    """Administrators implicitly satisfy every role requirement."""
    names = set(user.role_names)
    if RoleName.ADMINISTRATOR.value in names:
        return True
    return any(role.value in names for role in roles)


def require_roles(*roles: RoleName) -> Callable[[User], User]:
    """Build a dependency that allows only the given roles (or any administrator)."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if has_role(user, *roles):
            return user
        raise AuthorizationError(
            "Your role is not permitted to perform this action",
            details=[{"required_roles": [role.value for role in roles]}],
        )

    return dependency
