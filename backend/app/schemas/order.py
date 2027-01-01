from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, model_validator

from app.models.listing import ListingPlatform
from app.models.product import Personalisation
from app.models.order import ManualOrderChannel, OrderFulfilmentMethod, OrderStatus
from app.schemas.order_parcel import PostageChargeRead, ReplacementParcelRead


class OrderLineInput(BaseModel):
    product_id: int | None = None
    variant_id: int | None = None
    ordered_qty: int
    unit_price: Decimal | None = None
    currency: str | None = None

    @model_validator(mode="after")
    def _require_product_or_variant(self) -> "OrderLineInput":
        if self.product_id is None and self.variant_id is None:
            raise ValueError("A line needs either product_id or variant_id")
        return self


class OrderCreate(BaseModel):
    buyer_name: str | None = None
    buyer_note: str | None = None
    notes: str | None = None
    currency: str | None = None
    shipping_profile_id: int | None = None
    shipping_charged: Decimal | None = None
    # The order's own channel tag — see ManualOrderChannel. Distinct from the automatic
    # platform-sync `platform` field, which this never touches.
    manual_channel: ManualOrderChannel | None = None
    lines: list[OrderLineInput]


class OrderUpdate(BaseModel):
    buyer_name: str | None = None
    buyer_note: str | None = None
    notes: str | None = None
    shipping_profile_id: int | None = None
    shipping_charged: Decimal | None = None


class OrderLineQtyUpdate(BaseModel):
    ordered_qty: int


class DeallocateRequest(BaseModel):
    qty: int


class UnassignRequest(BaseModel):
    qty: int
    # For personalised units that were never actually personalised. Otherwise they are written off.
    back_to_stock: bool = False


class SetPersonalisedRequest(BaseModel):
    personalised: bool


class ReassignRequest(BaseModel):
    target_line_id: int
    qty: int


class BuildTarget(BaseModel):
    line_id: int
    order_id: int
    platform: ListingPlatform | None
    manual_channel: ManualOrderChannel | None
    external_order_id: str | None
    variation_text: str | None
    shortfall: int


class BuildAndAllocateRequest(BaseModel):
    qty_built: int = 0
    qty_failed: int = 0
    notes: str | None = None


class LineBuildPreview(BaseModel):
    shortfall: int
    free_stock: int
    suggested_qty: int
    can_build: bool
    reason: str | None = None
    # The line needs a unit of its own: suggested_qty ignores blank stock.
    custom: bool = False


class MapSkuRequest(BaseModel):
    product_id: int | None = None
    variant_id: int | None = None

    @model_validator(mode="after")
    def _require_product_or_variant(self) -> "MapSkuRequest":
        if self.product_id is None and self.variant_id is None:
            raise ValueError("Must map to either product_id or variant_id")
        return self


class CreateProductAndMapRequest(BaseModel):
    name: str
    sku: str | None = None


class SubstituteLineRequest(BaseModel):
    # Either a variation (its product is implied) or a variation-less product. A different
    # product from the line's own is allowed — "customer wants ceramic, not slate".
    variant_id: int | None = None
    product_id: int | None = None
    qty: int
    reason: str | None = None


class SubstitutionRef(BaseModel):
    substitution_id: int
    line_id: int
    product_name: str | None = None
    variant_name: str | None = None
    qty: int
    created_at: datetime


class OrderLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    product_id: int | None
    variant_id: int | None
    product_name: str | None = None
    variant_name: str | None = None
    sku: str | None
    ordered_qty: int
    allocated_qty: int
    shipped_qty: int
    short_shipped_qty: int = 0
    unit_price: Decimal | None
    currency: str | None
    external_line_id: str | None
    needs_mapping: bool
    cost_per_unit_snapshot: Decimal | None = None
    variation_text: str | None = None
    personalised: bool = False
    custom_qty: int = 0
    # The product's setting, so the order screen knows which actions a row offers.
    personalisation: Personalisation = Personalisation.none
    external_listing_id: str | None = None
    # Substitution provenance — see app.models.order_substitution.OrderLineSubstitution.
    # substituted_from is set when this line was itself created by a substitution;
    # substituted_to lists the still-active (not undone) substitutions made FROM this line.
    substituted_from: SubstitutionRef | None = None
    substituted_to: list[SubstitutionRef] = []


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: ListingPlatform | None
    manual_channel: ManualOrderChannel | None = None
    external_order_id: str | None
    status: OrderStatus
    buyer_name: str | None
    buyer_note: str | None
    order_placed_at: datetime
    shipped_at: datetime | None
    # Only meaningful while status is `allocated`: see services/packing.py.
    packed_at: datetime | None = None
    # What to pack a fully allocated order in, e.g. "Small box × 1".
    box_label: str | None = None
    ship_by_date: datetime | None = None
    # Collect vs. delivery, and the collect-by date for a collect order — currently only
    # ever set for Square orders (see app.models.order.OrderFulfilmentMethod). Null for
    # every other platform and for manual orders.
    fulfilment_method: OrderFulfilmentMethod | None = None
    collect_by: datetime | None = None
    cancelled_at: datetime | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    grand_total: Decimal | None = None
    subtotal: Decimal | None = None
    shipping_charged: Decimal | None = None
    shipping_profile_id: int | None = None
    shipping_profile_name: str | None = None
    shipping_cost_snapshot: Decimal | None = None
    tax_charged: Decimal | None = None
    vat_charged: Decimal | None = None
    discount_amount: Decimal | None = None
    refunded_amount: Decimal | None = None
    currency: str | None = None
    payment_fees: Decimal | None = None
    payment_net: Decimal | None = None
    payment_status: str | None = None
    financials_synced_at: datetime | None = None
    # The two halves of cost of goods, kept separate because they're sourced and frozen
    # differently: materials_cogs from each line's build-BOM snapshot (frozen at first
    # allocation), kitting_cogs from the order's kitting ledger (frozen at first
    # consumption). Both None-not-zero when there's nothing to report, so the UI can render
    # "—" rather than a confident zero.
    materials_cogs: Decimal | None = None
    kitting_cogs: Decimal | None = None
    net_profit: Decimal | None = None
    cogs_pending: bool = False
    # A shipped order that never recorded its postage cost — see routers/orders.py
    # _postage_cost_missing. Kept separate from cogs_pending because the two have
    # different causes and different fixes.
    postage_cost_missing: bool = False
    # Postage as net profit actually charges it — see routers/orders._effective_postage_cost.
    # postage_cost_actual is the marketplace's figure for the first shipping label (None
    # until a sync records one); postage_cost_effective is that when known, else
    # shipping_cost_snapshot. The profile estimate stays on shipping_cost_snapshot so the
    # two can be shown side by side.
    postage_cost_actual: Decimal | None = None
    postage_cost_effective: Decimal | None = None
    # Replacement parcels (services/order_parcels): their postage and cost of goods are
    # deducted from net_profit on top of the original shipment's. Both None when the
    # order has no parcels.
    replacement_postage: Decimal | None = None
    replacement_cogs: Decimal | None = None
    # True while any parcel a sync auto-created from a second label is still waiting for
    # the user to say what went in it — the order then also shows under "awaiting".
    replacement_parcels_need_review: bool = False
    postage_charges: list[PostageChargeRead] = []
    replacement_parcels: list[ReplacementParcelRead] = []
    sync_issue: str | None = None
    pending_marketplace_cancellation: bool = False
    # Two or more different parcel boxes on the order that nobody has confirmed yet — blocks
    # shipping; on a shipped order it means "shipped with several boxes, not yet reviewed".
    # See services/box_check.py.
    needs_box_check: bool = False
    box_check_confirmed_at: datetime | None = None
    tracking_number: str | None = None
    carrier: str | None = None
    # When a sync first saw the marketplace report it shipped. On an order still open here, the
    # two disagree — see Order.marketplace_shipped_at.
    marketplace_shipped_at: datetime | None = None
    lines: list[OrderLineRead] = []


class OrderPage(BaseModel):
    items: list[OrderRead]
    total: int
