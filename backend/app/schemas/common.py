"""Shared schema helpers: pagination envelope and the error envelope."""

from __future__ import annotations

from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, StringConstraints

T = TypeVar("T")

# A practical email format; avoids the extra `email-validator` dependency.
# Stored lower-cased so the functional unique index on lower(email) is respected.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
Email = Annotated[
    str,
    StringConstraints(
        pattern=EMAIL_PATTERN, max_length=255, to_lower=True, strip_whitespace=True
    ),
]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]] = []
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
