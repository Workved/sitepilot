"""Request bodies for the Material Directory and material orders."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class MaterialCreateIn(BaseModel):
    name: str = Field(max_length=200)
    unit: str
    category_id: uuid.UUID | None = None
    # Sizes or types it comes in: "20 mm", "25 mm".
    variants: list[str] = Field(default_factory=list, max_length=40)
    specification: str | None = Field(default=None, max_length=200)
    lead_time_days: int | None = None
    vendor_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class MaterialUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    unit: str | None = None
    category_id: uuid.UUID | None = None
    variants: list[str] | None = Field(default=None, max_length=40)
    specification: str | None = Field(default=None, max_length=200)
    lead_time_days: int | None = None
    active: bool | None = None
    vendor_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)


class CategoryCreateIn(BaseModel):
    name: str = Field(max_length=100)
    parent_id: uuid.UUID | None = None


class CategoryUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    # Sent as null: move to the top level.
    parent_id: uuid.UUID | None = None
    move: Literal["up", "down"] | None = None


class MaterialsMoveIn(BaseModel):
    material_ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    # null: take them out of every category.
    category_id: uuid.UUID | None = None


class OrderLineIn(BaseModel):
    material_id: uuid.UUID
    # The size or type, for a material that comes in several.
    variant: str | None = Field(default=None, max_length=60)
    vendor_id: uuid.UUID
    quantity: Decimal
    note: str | None = Field(default=None, max_length=300)


class OrderPlaceIn(BaseModel):
    project_id: uuid.UUID
    delivery_date: date
    notes: str | None = Field(default=None, max_length=1000)
    items: list[OrderLineIn] = Field(min_length=1, max_length=200)


class OrderCancelIn(BaseModel):
    reason: str = Field(max_length=1000)


class OrderResponseIn(BaseModel):
    response: Literal["accepted", "declined"]
    note: str | None = Field(default=None, max_length=1000)


class ReceivedLineIn(BaseModel):
    item_id: uuid.UUID
    received_quantity: Decimal | None = None


class OrderDeliveryIn(BaseModel):
    items: list[ReceivedLineIn] = Field(default_factory=list)
    note: str | None = Field(default=None, max_length=1000)


class DraftLineIn(BaseModel):
    item_id: uuid.UUID
    # 0 takes the line off the draft.
    quantity: Decimal = Field(ge=0, le=1_000_000)


class DraftUpdateIn(BaseModel):
    delivery_date: date | None = None
    vendor_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)
    items: list[DraftLineIn] | None = Field(default=None, max_length=200)


class DeliveryDateIn(BaseModel):
    """Move a sent order's delivery date; the vendor is asked to accept again."""
    delivery_date: date
    reason: str | None = Field(default=None, max_length=300)
