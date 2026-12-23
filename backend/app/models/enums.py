"""Shared enum-like value sets.

Stored in the database as VARCHAR + CHECK constraints (see model `__table_args__`).
Using string enums rather than native PostgreSQL ENUM types keeps migrations simple.
"""

from __future__ import annotations

from enum import StrEnum


class RoleName(StrEnum):
    ADMINISTRATOR = "ADMINISTRATOR"
    INVENTORY_MANAGER = "INVENTORY_MANAGER"
    ORDER_OPERATOR = "ORDER_OPERATOR"


class MovementType(StrEnum):
    RECEIPT = "RECEIPT"
    ADJUSTMENT = "ADJUSTMENT"
    RESERVATION = "RESERVATION"
    RELEASE = "RELEASE"
    FULFILLMENT = "FULFILLMENT"


class OrderStatus(StrEnum):
    DRAFT = "DRAFT"
    PLACED = "PLACED"
    RESERVED = "RESERVED"
    FULFILLED = "FULFILLED"
    CANCELLED = "CANCELLED"


class ReservationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RELEASED = "RELEASED"
    FULFILLED = "FULFILLED"


class ReferenceType(StrEnum):
    MANUAL = "MANUAL"
    ORDER = "ORDER"


def sql_in(values: type[StrEnum]) -> str:
    """Render a SQL IN-list of the enum's values for CHECK constraints."""
    return ", ".join(f"'{member.value}'" for member in values)
