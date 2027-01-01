import enum
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, portable_enum
from app.models.listing import ListingPlatform


class OrderStatus(str, enum.Enum):
    pending = "pending"
    allocated = "allocated"
    shipped = "shipped"
    cancelled = "cancelled"


class OrderFulfilmentMethod(str, enum.Enum):
    """Collect vs. delivery, read from a marketplace's own fulfilment data (currently only
    Square reports this — Etsy/eBay orders are always shipped, so this stays NULL for them).
    """

    collect = "collect"
    delivery = "delivery"


class ManualOrderChannel(str, enum.Enum):
    """A hand-entered order's own channel label — "Manual · direct sale" vs. "Etsy · keyed
    by hand" etc. Deliberately separate from `Order.platform`, which means "this order was
    pulled in by marketplace sync" and several call sites (see `platform` below) key off
    that to skip sync-owned recompute/reconciliation logic. Setting this column never
    implies sync involvement."""

    manual = "manual"
    etsy = "etsy"
    ebay = "ebay"


class Order(Base):
    """A customer order, placed either manually or pulled from a marketplace (Etsy etc).

    status is a cheap rollup recomputed from line quantities by the allocation service —
    never mutated independently. platform/external_order_id are NULL for manually-entered
    orders; Postgres treats multiple NULLs as distinct, so the uniqueness constraint below
    doesn't block manual orders from coexisting.
    """

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("platform", "external_order_id", name="uq_orders_platform_external_id"),
        # list_orders now sorts awaiting orders ahead of terminal ones via CASE expressions,
        # so it can't lean on this index for the full ordering — but the index still covers
        # the order_placed_at/id tie-breakers and keeps the count/offset scan off a full
        # table scan as marketplace sync accumulates order history.
        Index("ix_orders_order_placed_at_id", "order_placed_at", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[ListingPlatform | None] = mapped_column(
        portable_enum(ListingPlatform, name="listing_platform"), nullable=True
    )
    external_order_id: Mapped[str | None] = mapped_column(String, nullable=True)
    # The manually-entered channel tag — see ManualOrderChannel. Independent of `platform`
    # above; only ever set (or read) on orders created through the manual /orders/new flow.
    manual_channel: Mapped[ManualOrderChannel | None] = mapped_column(
        portable_enum(ManualOrderChannel, name="manual_order_channel"), nullable=True
    )
    status: Mapped[OrderStatus] = mapped_column(
        portable_enum(OrderStatus, name="order_status"), nullable=False, default=OrderStatus.pending
    )
    buyer_name: Mapped[str | None] = mapped_column(String, nullable=True)
    buyer_note: Mapped[str | None] = mapped_column(String, nullable=True)
    order_placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The marketplace's own fulfillment deadline (Etsy's expected_ship_date, eBay's
    # shipByDate) — refreshed on every sync like the financial fields below, since it's
    # marketplace-owned and never user-edited. NULL for manual orders and for any synced
    # order the marketplace didn't report one for.
    ship_by_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Collect vs. delivery — currently only ever set from Square's order fulfilments; NULL for
    # every other platform and for manual orders. See OrderFulfilmentMethod.
    fulfilment_method: Mapped[OrderFulfilmentMethod | None] = mapped_column(
        portable_enum(OrderFulfilmentMethod, name="order_fulfilment_method"), nullable=True
    )
    # The pickup date for a `collect` order (Square's fulfillments[].pickup_details.pickup_at).
    # Deliberately separate from ship_by_date rather than reusing it: a Square SHIPMENT
    # fulfilment carries no date field at all, and ship_by_date already has its own
    # unconditionally-refreshed semantics (the awaiting-orders sort — see
    # order_sync._apply_financials) that a collection date shouldn't be conflated with. NULL
    # for delivery orders and every other platform.
    collect_by: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Buyer-facing totals straight off the marketplace receipt — always available at
    # import time, refreshed on every later sync (see order_sync._upsert_order).
    grand_total: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    subtotal: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    shipping_charged: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    tax_charged: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    vat_charged: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    discount_amount: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    refunded_amount: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)

    # Etsy's own payment breakdown (getShopPaymentByReceiptId) — a separate API call from
    # the receipt, so these stay NULL until the order's payment has settled.
    payment_fees: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    payment_net: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    payment_status: Mapped[str | None] = mapped_column(String, nullable=True)
    financials_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Self-healing flag set by order_sync when a sync can't fully reconcile this order
    # (e.g. Etsy shows it shipped but nothing is allocated locally) — cleared automatically
    # once that reconciliation succeeds on a later sync. See order_sync._reconcile_status.
    sync_issue: Mapped[str | None] = mapped_column(String, nullable=True)
    # Set when a sync sees the marketplace report this order as cancelled — deliberately
    # NOT auto-applied (unlike sync_issue's self-healing), since a marketplace-reported
    # cancellation needs the user to actually choose a scrap/return-to-stock disposition
    # per line (see services/returns.py), not have it silently happen for them. Cleared
    # once the user runs the cancel flow themselves. Etsy's API has no seller-initiated
    # cancel/refund write endpoint, so this can only ever flow marketplace -> StockSmith,
    # never the other way.
    pending_marketplace_cancellation: Mapped[bool] = mapped_column(default=False, nullable=False)

    # Box check (services/box_check.py): a person's confirmation of which parcel box(es) an order
    # used, required when its items point at two or more different boxes. The signature is the
    # set of candidate box material ids at confirmation time (sorted, comma-joined), so a later
    # change to the order's items that alters the candidates no longer matches it and the order
    # needs checking again. On a shipped order, confirmed_at alone marks it as reviewed.
    box_check_signature: Mapped[str | None] = mapped_column(String, nullable=True)
    box_check_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # The shipping method used for this order (one profile per order — a single parcel,
    # not per line). For synced orders this defaults from the first resolvable line's
    # product/variant shipping_profile_id at import time (order_sync); for manual orders
    # it's picked by the user. Editable right up until ship_order freezes the cost below.
    shipping_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("shipping_profiles.id", ondelete="SET NULL"), nullable=True
    )
    # The shipping profile's cost, snapshotted once — on whichever ship_order call first
    # ships anything on this order (see services/allocation.ship_order) — so a shipped
    # order's cost/profit doesn't drift if the profile's cost changes later. Deliberately
    # frozen at ship time (not at order/line creation, unlike the build/kitting cost
    # snapshots on OrderLine) per an explicit product requirement.
    shipping_cost_snapshot: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)

    # Shipment tracking once the marketplace reports it (order_sync._apply_financials).
    # A single pair covers the common single-package case; a rare multi-package shipment
    # only surfaces its first tracking number here.
    tracking_number: Mapped[str | None] = mapped_column(String, nullable=True)
    carrier: Mapped[str | None] = mapped_column(String, nullable=True)

    # When a sync first saw the marketplace report this order shipped. Kept apart from status:
    # an order can be shipped on the marketplace yet still open here (held for a box check, or
    # nothing allocated), and the sync only fetches orders changed since its last run, so it
    # may never report it again. Open + set = the two disagree (the Orders list "Shipped on
    # marketplace" filter).
    marketplace_shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Set when someone marks the order packed (services/packing.py). Cleared if its items change.
    packed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    lines: Mapped[list["OrderLine"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    shipping_profile: Mapped["ShippingProfile | None"] = relationship()
    # Parcels sent after the original shipment and the marketplace label purchases behind
    # them — see models/order_parcel.py. Neither is sale demand; the lines above are.
    replacement_parcels: Mapped[list["OrderReplacementParcel"]] = relationship(  # noqa: F821
        back_populates="order", cascade="all, delete-orphan", order_by="OrderReplacementParcel.sent_at"
    )
    postage_charges: Mapped[list["OrderPostageCharge"]] = relationship(  # noqa: F821
        back_populates="order", cascade="all, delete-orphan", order_by="OrderPostageCharge.sequence"
    )


class OrderLine(Base):
    """A single product/variant line within an Order, tracking fulfillment through three
    monotonic-ish counters: ordered_qty (what was bought), allocated_qty (how much on-hand
    stock is currently reserved for it — can go up and down as stock is allocated/
    deallocated), shipped_qty (how much has actually left the building — only increases).

    product_id/variant_id are nullable to support needs_mapping lines pulled from a
    marketplace whose SKU didn't match anything in our catalog yet — sku holds the raw
    text so the user has something to map from.

    ordered_qty can legitimately be 0: a line fully moved onto a replacement variant by
    services/order_substitution.py (see OrderLineSubstitution) is deliberately kept around
    at 0 rather than deleted, so its AllocationEvent/OrderLineReturn history — and the
    substitution's own undo path — survive. A 0-qty line is inert everywhere else: it
    contributes nothing to sums, and `allocated_qty < ordered_qty` (buildability's
    awaiting-inventory query, _recompute_order_status) is never true for it.
    """

    __tablename__ = "order_lines"
    __table_args__ = (
        CheckConstraint("ordered_qty >= 0", name="ck_order_lines_ordered_qty_nonneg"),
        CheckConstraint(
            "short_shipped_qty >= 0 AND allocated_qty + short_shipped_qty <= ordered_qty",
            name="ck_order_lines_short_shipped_qty_range",
        ),
        CheckConstraint(
            "allocated_qty >= 0 AND allocated_qty <= ordered_qty", name="ck_order_lines_allocated_qty_range"
        ),
        CheckConstraint(
            "shipped_qty >= 0 AND shipped_qty <= allocated_qty", name="ck_order_lines_shipped_qty_range"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=True)
    variant_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="RESTRICT"), nullable=True
    )
    ordered_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    allocated_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shipped_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Units the order was recorded as shipping but physically never left (see
    # allocation.correct_shipped_qty). Taken out of shipped_qty/allocated_qty and stock
    # restored, but still part of ordered_qty: the buyer bought them, and the missing
    # units go out as a replacement parcel. Counts as fulfilled for status purposes, so
    # the order stays shipped and nothing tries to allocate or ship them again.
    short_shipped_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    unit_price: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    external_line_id: Mapped[str | None] = mapped_column(String, nullable=True)
    sku: Mapped[str | None] = mapped_column(String, nullable=True)
    needs_mapping: Mapped[bool] = mapped_column(default=False, nullable=False)

    # Buyer-supplied personalization/customization text for this line (Etsy transaction
    # variations). Set once at import (see order_sync._upsert_lines) — never mutated,
    # matching every other field on a marketplace-sourced line.
    variation_text: Mapped[str | None] = mapped_column(String, nullable=True)

    # Set at import when the buyer sent personalisation text; the user can tick or untick it.
    # Only matters on a product whose personalisation is "optional" (see services/personalisation).
    personalised: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    # Allocated-but-unshipped units built or personalised for this line. They are this buyer's
    # alone: releasing them writes them off rather than returning them to sellable stock.
    custom_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    # The marketplace listing this line was sold from (Etsy transaction.listing_id). Set
    # once at import, attribution only: stock matching stays by SKU so that several
    # listings sharing a SKU all draw on one pool. NULL for lines imported before this
    # was captured and for marketplaces that don't report it.
    external_listing_id: Mapped[str | None] = mapped_column(String, nullable=True)

    # Build-BOM cost per unit, snapshotted once at the line's first allocation (see
    # order_costs.compute_line_cost_snapshot, called from allocation._allocate_line) —
    # deliberately frozen at that point, not recomputed later, so a historical order's
    # cost-of-goods doesn't drift as material costs change. NULL until the line has ever
    # been allocated, meaning COGS for it isn't known yet — see OrderRead.cogs_pending.
    #
    # Build BOM only: packaging is consumed per ORDER, not per unit (one box ships three
    # units), so kitting cost lives on OrderKittingAllocation.unit_cost_snapshot and is
    # summed order-wide by kitting.get_kitting_cogs_by_order. A per-unit kitting rate used
    # to sit here alongside this column and systematically over-charged every multi-unit
    # order, because auto_apply_multiunit_kitting_override had already capped the physical
    # consumption at one.
    cost_per_unit_snapshot: Mapped[float | None] = mapped_column(Numeric(14, 6), nullable=True)

    order: Mapped["Order"] = relationship(back_populates="lines")
    product: Mapped["Product | None"] = relationship()
    variant: Mapped["ProductVariant | None"] = relationship()
