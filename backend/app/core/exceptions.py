"""Domain-level exceptions.

Services raise these; the API layer maps them to a consistent HTTP error envelope.
Keeping them independent of HTTP makes the service layer framework-agnostic and
easily testable.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base class for expected, business-level errors."""

    code: str = "internal_error"
    http_status: int = 500

    def __init__(self, message: str, *, details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []


class ValidationError(DomainError):
    code = "validation_error"
    http_status = 422


class NotFoundError(DomainError):
    code = "not_found"
    http_status = 404


class ConflictError(DomainError):
    code = "conflict"
    http_status = 409


class InsufficientStockError(DomainError):
    code = "insufficient_stock"
    http_status = 409


class InvalidStateTransitionError(DomainError):
    code = "invalid_transition"
    http_status = 409


class AuthenticationError(DomainError):
    code = "unauthenticated"
    http_status = 401


class AuthorizationError(DomainError):
    code = "forbidden"
    http_status = 403


class ConfigurationError(DomainError):
    code = "configuration_error"
    http_status = 500
