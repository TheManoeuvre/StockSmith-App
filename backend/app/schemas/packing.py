from datetime import datetime

from pydantic import BaseModel

from app.models.listing import ListingPlatform


class PackRequest(BaseModel):
    order_ids: list[int]
    packed: bool = True


class PackResult(BaseModel):
    order_ids: list[int]
    problems: list[str]


class PackLineRead(BaseModel):
    id: int
    name: str | None
    sku: str | None
    qty: int
    personalisation: str | None


class PackOrderRead(BaseModel):
    order_id: int
    ref: str
    platform: ListingPlatform | None
    due: datetime | None
    shipping_profile_name: str | None
    packed: bool
    box: str | None
    lines: list[PackLineRead]


class PackListRead(BaseModel):
    orders: list[PackOrderRead]
    problems: list[str]
