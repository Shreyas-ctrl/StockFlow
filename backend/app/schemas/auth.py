"""Authentication schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import Email


class LoginRequest(BaseModel):
    email: Email
    password: str = Field(min_length=1)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    is_active: bool
    roles: list[str]

    @field_validator("roles", mode="before")
    @classmethod
    def _role_names(cls, value: object) -> list[str]:
        if value is None:
            return []
        return [item if isinstance(item, str) else item.name for item in value]  # type: ignore[union-attr]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
