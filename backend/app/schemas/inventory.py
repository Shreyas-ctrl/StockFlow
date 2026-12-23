"""Inventory balance, movement, receipt and adjustment schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BalanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    warehouse_id: int
    quantity_on_hand: int
    quantity_reserved: int
    quantity_available: int
    updated_at: datetime


class MovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    warehouse_id: int
    movement_type: str
    quantity_delta_on_hand: int
    quantity_delta_reserved: int
    on_hand_after: int
    reserved_after: int
    reference_type: str | None = None
    reference_id: int | None = None
    order_item_id: int | None = None
    reason: str | None = None
    actor_user_id: int | None = None
    request_id: str | None = None
    created_at: datetime


class ReceiptRequest(BaseModel):
    product_id: int = Field(gt=0)
    warehouse_id: int = Field(gt=0)
    quantity: int = Field(gt=0)
    reason: str | None = Field(default=None, max_length=255)


class AdjustmentRequest(BaseModel):
    product_id: int = Field(gt=0)
    warehouse_id: int = Field(gt=0)
    quantity_delta: int
    reason: str = Field(min_length=1, max_length=255)


class StockOperationResponse(BaseModel):
    balance: BalanceOut
    movement: MovementOut
