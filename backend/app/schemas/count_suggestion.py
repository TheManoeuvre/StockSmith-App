from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


class SuggestedItem(BaseModel):
    material_id: int | None = None
    product_id: int | None = None
    variant_id: int | None = None
    name: str
    never_counted: bool
    days_overdue: int | None = None
    # Why it was picked when nothing is due.
    on_orders: int | None = None
    weeks_of_supply: Decimal | None = None
    next_due_at: datetime | None = None


class CountStats(BaseModel):
    due: int
    never_counted: int
    counted_this_week: int
    # Open takes with every line counted, and the lines on them.
    waiting_takes: int
    awaiting_approval: int
    # Due and not on any open take.
    still_due: int


class CountSuggestion(BaseModel):
    kind: Literal["due", "busy", "upcoming", "none"]
    # Set for "due": the shelf or category, and the location to count by if it is a shelf.
    title: str | None = None
    location_id: int | None = None
    items: list[SuggestedItem]
    alternatives: int
    stats: CountStats


class LineItemInfo(BaseModel):
    """Extra detail about the item on a stock take line, for the tablet's side panel."""

    line_id: int
    kept_in: str | None
    last_counted_at: datetime | None
    weekly_use: Decimal | None
    # The material photo's cache key; None when it has no photo.
    material_image_at: datetime | None
    product_asset_id: int | None
