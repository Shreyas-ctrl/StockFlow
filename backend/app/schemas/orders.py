"""Order schemas."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class OrderItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    warehouse_id: int = Field(gt=0)
    quantity: int = Field(gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=1, max_length=255)
    customer_email: str | None = Field(default=None, max_length=255)
    notes: str | None = None
    items: list[OrderItemCreate] = Field(min_length=1)


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    sku: str
    warehouse_id: int
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    reservation_status: str | None = None


class OrderHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None = None
    to_status: str
    changed_by: int | None = None
    reason: str | None = None
    created_at: datetime


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_number: str
    status: str
    customer_name: str
    customer_email: str | None = None
    notes: str | None = None
    total_amount: Decimal
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime
    placed_at: datetime | None = None
    reserved_at: datetime | None = None
    fulfilled_at: datetime | None = None
    cancelled_at: datetime | None = None
    items: list[OrderItemOut] = Field(default_factory=list)
    history: list[OrderHistoryOut] = Field(default_factory=list)


class PlaceResultOut(BaseModel):
    order: OrderOut
    reservation_failed: bool = False
    failure_details: list[dict[str, Any]] = Field(default_factory=list)


class CancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=255)
