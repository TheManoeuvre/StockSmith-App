from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.location import PlacementEventKind


class ItemRefIn(BaseModel):
    """Exactly one of: a material, or a product (optionally with a variant)."""

    material_id: int | None = None
    product_id: int | None = None
    variant_id: int | None = None


class LocationCreate(BaseModel):
    name: str = Field(min_length=1)
    parent_id: int | None = None
    notes: str | None = None


class LocationUpdate(BaseModel):
    name: str | None = None
    notes: str | None = None
    # Present-and-null means "move to top level", so the router checks model_fields_set.
    parent_id: int | None = None


class LocationOrderRequest(BaseModel):
    parent_id: int | None = None
    # Every live location inside the parent, in walk order. None goes back to A-Z.
    ids: list[int] | None = None


class LocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int | None
    name: str
    code: str
    notes: str | None
    archived: bool
    position: int | None = None
    own_items: int
    rolled_up_items: int
    needs_attention: bool


class LocationTreeRead(BaseModel):
    locations: list[LocationRead]
    total_locations: int
    attention_locations: int
    empty_locations: int
    unplaced_items: int
    placeable_items: int


class RangeRequest(BaseModel):
    parent_id: int | None = None
    pattern: str


class RangePreviewName(BaseModel):
    name: str
    exists: bool


class RangePreviewRead(BaseModel):
    names: list[RangePreviewName]
    new_count: int
    error: str | None = None


class PathSegment(BaseModel):
    id: int
    name: str


class ContentRowRead(BaseModel):
    placement_id: int
    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    sku: str | None
    unit: str
    qty: Decimal
    is_primary: bool
    drift: Decimal


class HistoryRead(BaseModel):
    id: int
    kind: PlacementEventKind
    item_name: str
    qty: Decimal
    from_path: str | None
    to_path: str | None
    reason: str | None
    created_at: datetime


class LocationDetailRead(BaseModel):
    id: int
    parent_id: int | None
    name: str
    code: str
    notes: str | None
    archived: bool
    is_awaiting_orders: bool
    path: list[PathSegment]
    contents: list[ContentRowRead]
    children: list[LocationRead]
    history: list[HistoryRead]
    history_count: int


class PlaceRequest(ItemRefIn):
    location_id: int
    qty: Decimal


class MoveItemRequest(ItemRefIn):
    from_location_id: int
    to_location_id: int
    qty: Decimal


class EmptyIntoRequest(BaseModel):
    to_location_id: int


class EmptyIntoResult(BaseModel):
    moved: int


class QtyRequest(BaseModel):
    qty: Decimal


class PlacementRead(BaseModel):
    id: int
    location_id: int
    location_path: list[str]
    qty: Decimal
    is_primary: bool


class PutAwayPreference(BaseModel):
    material_id: int | None = None
    product_id: int | None = None
    variant_id: int | None = None
    ask: bool


class ReplenishRead(BaseModel):
    to_location_id: int
    to_path: list[str]
    from_location_id: int
    from_path: list[str]
    qty: Decimal


class StoredInRead(BaseModel):
    name: str
    unit: str
    total: Decimal
    placed: Decimal
    unassigned: Decimal
    drift: Decimal
    follows_stock: bool
    # Set when the primary place is empty but another still holds stock.
    replenish: ReplenishRead | None = None
    ask_to_put_away: bool = True
    placements: list[PlacementRead]


class ItemSummaryRead(BaseModel):
    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    sku: str | None
    unit: str
    primary_path: list[str] | None
    extra_places: int
    placed: Decimal
    total: Decimal
    drift: Decimal


class VariantStoredRead(BaseModel):
    variant_id: int
    variant_name: str
    follows_default: bool
    stored: StoredInRead


class ProductStoredRead(BaseModel):
    default_location_id: int | None
    default_path: list[str] | None
    variants: list[VariantStoredRead]


class DefaultLocationRequest(BaseModel):
    # None clears the default.
    location_id: int | None


class KeepVariantsRequest(BaseModel):
    variant_ids: list[int] = Field(min_length=1)
    # None means the product's default.
    location_id: int | None = None


class LimitRequest(ItemRefIn):
    location_id: int
    max_qty: Decimal
    # Both, or neither for a limit that only caps the location.
    top_up_at: Decimal | None = None
    source_location_id: int | None = None


class LimitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    location_id: int
    location_path: list[str]
    max_qty: Decimal
    top_up_at: Decimal | None
    source_location_id: int | None
    source_path: list[str] | None
    warning: str | None = None


class TopUpRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    unit: str
    from_location_id: int
    from_path: list[str]
    to_location_id: int
    to_path: list[str]
    held: Decimal
    max_qty: Decimal
    qty: Decimal
    muted: str | None


class ArrivalIn(ItemRefIn):
    """Stock that has just come in. ``build_id`` or ``for_orders`` say how much of it orders have
    already claimed; with neither it is worked out from what open orders are short of."""

    qty: Decimal
    build_id: int | None = None
    for_orders: Decimal | None = None


class SplitPreviewRequest(BaseModel):
    items: list[ArrivalIn]


class SplitRowIn(BaseModel):
    location_id: int
    qty: Decimal


class SplitItemIn(ArrivalIn):
    rows: list[SplitRowIn]


class SplitApplyRequest(BaseModel):
    items: list[SplitItemIn]


class SplitRowRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    location_id: int | None
    qty: Decimal
    kind: str


class SplitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    unit: str
    qty: Decimal
    rows: list[SplitRowRead]
    ask: bool
    unplaced_item: bool


class SurplusRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    unit: str
    location_id: int
    qty: Decimal


class TopUpSkipRequest(ItemRefIn):
    location_id: int
    # Ticked unless the user unticks it, so nothing is muted by accident.
    remind: bool = True
