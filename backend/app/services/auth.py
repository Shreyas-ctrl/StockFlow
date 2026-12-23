"""Authentication service: verify credentials and issue access tokens."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import create_access_token, verify_password
from app.models.user import User
from app.repositories.users import UserRepository


class AuthService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.users = UserRepository(session)

    def authenticate(self, email: str, password: str) -> User:
        """Return the user for valid credentials, else raise ``AuthenticationError``.

        The same error is returned for an unknown email and a wrong password so the
        response does not reveal whether an account exists.
        """
        user = self.users.get_by_email(email)
        if user is None or not verify_password(password, user.password_hash):
            raise AuthenticationError("Invalid email or password")
        if not user.is_active:
            raise AuthenticationError("User account is inactive")
        return user

    def create_token(self, user: User) -> tuple[str, int]:
        settings = get_settings()
        token = create_access_token(user.id)
        return token, settings.access_token_expire_minutes * 60
