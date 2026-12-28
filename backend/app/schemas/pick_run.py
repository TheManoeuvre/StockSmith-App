from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models.pick_run import PickLineState


class PickReadinessRead(BaseModel):
    ready: list[int]
    # order id -> why it can't go on a list now
    excluded: dict[int, str]


class PickRunCreate(BaseModel):
    # None picks every ready order.
    order_ids: list[int] | None = None


class PickRequest(BaseModel):
    # How many were actually there; None means all of them.
    found: Decimal | None = None


class PickOrderShare(BaseModel):
    order_id: int
    ref: str
    qty: Decimal


class PickLineRead(BaseModel):
    id: int
    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    sku: str | None
    unit: str
    location_id: int | None
    location_path: list[str] | None
    qty: Decimal
    state: PickLineState
    orders: list[PickOrderShare]
    note: str | None


class PickRunRead(BaseModel):
    id: int
    created_at: datetime
    finished_at: datetime | None
    order_ids: list[int]
    order_refs: list[str]
    lines: list[PickLineRead]
    # Lines "mark all picked" couldn't move, and why.
    problems: list[str] = []


class PickRunSummary(BaseModel):
    id: int
    created_at: datetime
    order_count: int
    picked: int
    to_pick: int
