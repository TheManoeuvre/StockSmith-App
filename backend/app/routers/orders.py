import re
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import String, case, cast, delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.deps import get_db, require_auth
from app.models.kitting import OrderKittingOverride
from app.models.listing import ListingPlatform
from app.models.order import Order, OrderLine, OrderStatus
from app.models.order_parcel import OrderReplacementParcel, OrderReplacementParcelItem
from app.models.order_substitution import OrderLineSubstitution
from app.models.product import Personalisation, Product
from app.models.shipping_profile import ShippingProfile
from app.models.sku_alias import SkuAlias
from app.models.variant import ProductVariant
from app.schemas.kitting import OrderKittingOverrideLine, OrderKittingSummary
from app.schemas.box_check import BoxCheckConfirm, BoxCheckPreview, BoxCheckRead
from app.schemas.packing import PackListRead, PackRequest, PackResult
from app.schemas.order import (
    BuildAndAllocateRequest,
    LineBuildPreview,
    CreateProductAndMapRequest,
    BuildTarget,
    DeallocateRequest,
    ReassignRequest,
    SetPersonalisedRequest,
    UnassignRequest,
    MapSkuRequest,
    OrderCreate,
    OrderLineQtyUpdate,
    OrderLineRead,
    OrderPage,
    OrderRead,
    OrderUpdate,
    SubstituteLineRequest,
    SubstitutionRef,
)
from app.schemas.order_parcel import (
    PostageChargeRead,
    ReplacementParcelCreate,
    ReplacementParcelItemRead,
    ReplacementParcelRead,
    ReplacementParcelUpdate,
)
from app.schemas.order_return import CancellationPreview, OrderCancelRequest
from app.services import allocation, box_check, demand, order_line_build, order_parcels, order_personalisation, order_substitution, packing, returns
from app.services.notification_alerts import resolve_order_cancellation_pending_alert
from app.services.order_parcels import ReplacementCosts, get_replacement_costs_by_order
from app.services.shipping_profiles import resolve_shipping_price_for_platform
from app.services.csv_io import export_orders_csv
from app.services.kitting import (
    apply_default_kitting_bom,
    get_kitting_cogs_by_order,
    get_order_kitting_summary,
    reconcile_order_kitting,
)
from app.services.variants import compute_full_sku

router = APIRouter(prefix="/orders", tags=["orders"], dependencies=[Depends(require_auth)])


async def _get_order_with_lines(session: AsyncSession, order_id: int) -> Order:
    # populate_existing forces a fresh load even if this Order is already in the session's
    # identity map with stale lines — several endpoints below fetch the same order twice
    # in one request (once before mutating, once after) and would otherwise see cached data.
    result = await session.execute(
        select(Order)
        .where(Order.id == order_id)
        .options(
            selectinload(Order.lines).selectinload(OrderLine.product),
            selectinload(Order.lines).selectinload(OrderLine.variant),
            selectinload(Order.shipping_profile),
            selectinload(Order.replacement_parcels)
            .selectinload(OrderReplacementParcel.items)
            .selectinload(OrderReplacementParcelItem.product),
            selectinload(Order.replacement_parcels)
            .selectinload(OrderReplacementParcel.items)
            .selectinload(OrderReplacementParcelItem.variant),
            selectinload(Order.replacement_parcels)
            .selectinload(OrderReplacementParcel.items)
            .selectinload(OrderReplacementParcelItem.material),
            selectinload(Order.replacement_parcels).selectinload(OrderReplacementParcel.charge),
            selectinload(Order.postage_charges),
        )
        .execution_options(populate_existing=True)
    )
    order = result.scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


async def _get_line(session: AsyncSession, line_id: int) -> OrderLine:
    line = await session.get(OrderLine, line_id)
    if line is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order line not found")
    return line


async def _remember_sku(
    session: AsyncSession,
    platform: ListingPlatform,
    external_sku: str,
    product_id: int,
    variant_id: int | None,
) -> None:
    """Backfills the product's own SKU if it doesn't have one yet, or — if it already has
    a different SKU of its own — remembers external_sku as a SkuAlias so future orders
    match automatically without this same line needing to be mapped by hand again."""
    product = await session.get(Product, product_id)
    if variant_id is not None:
        variant = await session.get(ProductVariant, variant_id)
        current_full_sku = compute_full_sku(product.sku, variant.sku_suffix)
    else:
        current_full_sku = product.sku

    if not current_full_sku:
        if not product.sku:
            product.sku = external_sku
        return

    if current_full_sku == external_sku:
        return

    existing = await session.execute(
        select(SkuAlias.id).where(SkuAlias.platform == platform, SkuAlias.external_sku == external_sku)
    )
    if existing.scalar_one_or_none() is None:
        session.add(SkuAlias(platform=platform, external_sku=external_sku, product_id=product_id, variant_id=variant_id))


def _materials_cogs(order: Order) -> Decimal | None:
    """The build-BOM half of cost of goods: each line's snapshotted cost per unit across its
    shipped_qty. Packaging is deliberately NOT here — it's consumed per order, not per unit
    (see kitting.get_kitting_cogs_by_order).

    Returns None rather than 0 when no shipped line carries a snapshot at all, so a caller
    can render "—" instead of asserting the goods were free."""
    total = Decimal(0)
    found = False
    for line in order.lines:
        if line.shipped_qty <= 0 or line.cost_per_unit_snapshot is None:
            continue
        found = True
        total += Decimal(line.cost_per_unit_snapshot) * line.shipped_qty
    return total if found else None


def _effective_postage_cost(order: Order, replacement: ReplacementCosts | None) -> Decimal | None:
    """The postage figure net profit charges: the marketplace's actual cost for the first
    label when a sync has recorded one (order_parcels.apply_postage_charges), else the
    shipping-profile estimate frozen at ship time. None only when neither exists — the
    profile figure stays on OrderRead.shipping_cost_snapshot either way, so the UI can
    show actual vs. estimate side by side."""
    if replacement is not None and replacement.first_label_amount is not None:
        return replacement.first_label_amount
    return Decimal(order.shipping_cost_snapshot) if order.shipping_cost_snapshot is not None else None


def _compute_net_profit(
    order: Order,
    materials_cogs: Decimal | None,
    kitting_cogs: Decimal | None,
    replacement: ReplacementCosts | None = None,
) -> Decimal | None:
    """Order Value Paid + Postage Paid - Platform Fees - Postage cost - Cost of Goods
    - Replacement postage - Replacement cost of goods.

    Order Value Paid (subtotal) and Postage Paid (shipping_charged) are what the buyer
    paid, straight off the marketplace receipt (or, for a manual order, derived from its
    own lines — see create_order/_recompute_manual_order_totals). Platform Fees
    (payment_fees) is the full marketplace deduction — for Etsy, aggregated from the
    payment-account ledger once the order has shipped (see platforms/etsy.py
    _fetch_platform_fees_total), since the per-receipt Payments endpoint only reports
    the card-processing portion of it. Postage cost is the marketplace's own figure for
    the first shipping label when a sync has recorded one, else the assigned Shipping
    Profile's cost frozen at ship time (see _effective_postage_cost).

    Replacement parcels (services/order_parcels) add their own postage — each parcel's
    linked marketplace label, or the figure the user typed — and their own cost of goods,
    every item's cost frozen when the parcel was recorded. Both are already summed per
    order in `replacement` (get_replacement_costs_by_order), batched the same way
    kitting_cogs is.

    Cost of Goods arrives in two halves, computed elsewhere and passed in, because they're
    sourced and frozen differently. materials_cogs (_materials_cogs) is per line: the
    build-BOM cost per unit across shipped_qty, frozen at first allocation (see
    allocation._allocate_line). kitting_cogs (kitting.get_kitting_cogs_by_order) is per
    ORDER: what the kitting ledger actually consumed, valued at the cost frozen when it was
    consumed. Packaging can't be a per-unit rate — one box ships three units, and
    auto_apply_multiunit_kitting_override encodes exactly that. Both halves count only
    shipped units: cost isn't real until they've left the building.

    Returns None rather than a misleading number when Order Value Paid isn't known yet
    (a marketplace order whose financials haven't synced, or a manual order created
    before this field was tracked)."""
    if order.subtotal is None:
        return None

    revenue = Decimal(order.subtotal) + Decimal(order.shipping_charged or 0) - Decimal(order.refunded_amount or 0)
    platform_fees = Decimal(order.payment_fees or 0)
    postage_cost = _effective_postage_cost(order, replacement) or Decimal(0)
    cogs = (materials_cogs or Decimal(0)) + (kitting_cogs or Decimal(0))
    replacement_postage = replacement.parcel_postage if replacement is not None else Decimal(0)
    replacement_cogs = (replacement.items_cogs if replacement is not None else None) or Decimal(0)

    return revenue - platform_fees - postage_cost - cogs - replacement_postage - replacement_cogs


def _cogs_pending(order: Order) -> bool:
    """True when at least one line that should have a cost by now (it's been allocated,
    or shipped, or is simply awaiting its first allocation) still has no snapshot — the
    signal a UI should show as "COGS pending" rather than silently reading net_profit as
    though that line cost nothing.

    Materials only, deliberately. Kitting has no per-line snapshot to be missing; a shipped
    order whose kitting ledger drifted is a data-repair problem
    (scripts/backfill_order_kitting_ledger.py), not something to flag on every read.

    ordered_qty == 0 is excluded: that's a line a variant substitution moved its entire
    quantity off of (see OrderLineSubstitution), kept around by design rather than deleted.
    It was never going to be allocated or shipped, so a missing snapshot there isn't a
    real gap — it's the replacement line (with its own product_id/qty) that matters."""
    return any(
        not line.needs_mapping
        and line.product_id is not None
        and line.ordered_qty > 0
        and line.cost_per_unit_snapshot is None
        for line in order.lines
    )


def _postage_cost_missing(order: Order, replacement: ReplacementCosts | None = None) -> bool:
    """True when an order has shipped without ever recording what the postage cost — the
    signal a UI should show instead of letting net_profit read as though postage were free.

    Deliberately NOT folded into cogs_pending. That flag means "a line hasn't been allocated
    yet", says so in its copy, and is fixed by allocating the line; this one is fixed by
    assigning the product a shipping profile. Merging them would make both messages wrong
    half the time.

    The shipped gate is the whole rule: shipping_cost_snapshot is legitimately NULL on every
    order that hasn't shipped, since ship_order is what freezes it. Only once the units have
    physically left the building does a missing figure mean a real cost went unrecorded.

    Should be permanently empty for orders placed after the fixes in
    order_costs.default_order_shipping_profile landed, which makes it a standing regression
    check on that path rather than only a disclaimer about historical rows.

    A synced first label counts as a recorded cost too — the marketplace's figure is the
    better one, and an order without a profile but with a real label isn't missing
    anything."""
    return order.status == OrderStatus.shipped and _effective_postage_cost(order, replacement) is None


async def _recompute_manual_order_totals(session: AsyncSession, order: Order) -> None:
    """Manual orders have no marketplace receipt to source subtotal/grand_total from —
    this derives them from the order's own lines whenever ordered_qty or
    shipping_charged changes, so "Order Value Paid" stays accurate for the net-profit
    breakdown above. A no-op for synced orders (subtotal always comes from the receipt)."""
    if order.platform is not None:
        return
    result = await session.execute(select(OrderLine).where(OrderLine.order_id == order.id))
    lines = list(result.scalars())
    if not any(l.unit_price is not None for l in lines):
        return
    subtotal = sum((Decimal(l.unit_price or 0) * l.ordered_qty for l in lines), Decimal(0))
    order.subtotal = subtotal
    order.grand_total = subtotal + Decimal(order.shipping_charged or 0)


def _serialize_parcel(parcel: OrderReplacementParcel) -> ReplacementParcelRead:
    items = []
    items_cost: Decimal | None = None
    for item in parcel.items:
        qty = Decimal(item.qty)
        unit_cost = Decimal(item.unit_cost_snapshot) if item.unit_cost_snapshot is not None else None
        line_cost = qty * unit_cost if unit_cost is not None else None
        if line_cost is not None:
            items_cost = (items_cost or Decimal(0)) + line_cost
        items.append(
            ReplacementParcelItemRead(
                id=item.id,
                product_id=item.product_id,
                variant_id=item.variant_id,
                material_id=item.material_id,
                product_name=item.product.name if item.product else None,
                variant_name=item.variant.variant_name if item.variant else None,
                material_name=item.material.name if item.material else None,
                material_unit=item.material.unit if item.material and item.material.unit else None,
                qty=qty,
                unit_cost_snapshot=unit_cost,
                line_cost=line_cost,
            )
        )
    charge = PostageChargeRead.model_validate(parcel.charge) if parcel.charge is not None else None
    # A linked label wins over the typed figure — unless it's a bulk label with no
    # per-order amount, which is exactly the case the typed figure exists for.
    if charge is not None and charge.amount is not None:
        effective: Decimal | None = charge.amount
    elif parcel.postage_cost is not None:
        effective = Decimal(parcel.postage_cost)
    else:
        effective = None
    return ReplacementParcelRead(
        id=parcel.id,
        order_id=parcel.order_id,
        reason=parcel.reason,
        source=parcel.source,
        needs_review=parcel.needs_review,
        postage_cost=parcel.postage_cost,
        effective_postage=effective,
        postage_charge=charge,
        tracking_number=parcel.tracking_number,
        carrier=parcel.carrier,
        notes=parcel.notes,
        sent_at=parcel.sent_at,
        created_at=parcel.created_at,
        items=items,
        items_cost=items_cost,
    )


def _serialize_order(
    order: Order,
    kitting_cogs: Decimal | None,
    substitutions: list[OrderLineSubstitution] = (),
    replacement: ReplacementCosts | None = None,
    needs_box_check: bool = False,
    box_label: str | None = None,
) -> OrderRead:
    """kitting_cogs is passed in rather than computed here because it needs a DB round-trip
    and this stays synchronous — list_orders fetches one aggregate for its whole page. Single
    order? Use _serialize_one. `replacement` (get_replacement_costs_by_order) is batched the
    same way; None means the order has no labels and no parcels. needs_box_check comes from
    box_check.get_box_check_flags (a page at a time) for the same reason.

    substitutions is likewise pre-fetched (see _load_substitutions) rather than queried
    here — it's scoped to whatever batch of orders the caller is serializing, filtered
    below to just this order's own lines. Only active (not yet undone) rows are surfaced;
    a reverted substitution has nothing left to show — the line it created sits at
    ordered_qty 0 same as if it had never been allocated any demand."""
    lines_by_id = {line.id: line for line in order.lines}
    subs_by_original: dict[int, list[OrderLineSubstitution]] = {}
    subs_by_new: dict[int, OrderLineSubstitution] = {}
    for sub in substitutions:
        if sub.reverted_at is not None:
            continue
        if sub.original_line_id in lines_by_id:
            subs_by_original.setdefault(sub.original_line_id, []).append(sub)
        if sub.new_line_id in lines_by_id:
            subs_by_new[sub.new_line_id] = sub

    def _ref(sub: OrderLineSubstitution, other_line_id: int) -> SubstitutionRef:
        other = lines_by_id.get(other_line_id)
        return SubstitutionRef(
            substitution_id=sub.id,
            line_id=other_line_id,
            product_name=other.product.name if other and other.product else None,
            variant_name=other.variant.variant_name if other and other.variant else None,
            qty=sub.qty,
            created_at=sub.created_at,
        )

    lines = [
        OrderLineRead(
            id=line.id,
            order_id=line.order_id,
            product_id=line.product_id,
            variant_id=line.variant_id,
            product_name=line.product.name if line.product else None,
            variant_name=line.variant.variant_name if line.variant else None,
            sku=line.sku,
            ordered_qty=line.ordered_qty,
            allocated_qty=line.allocated_qty,
            shipped_qty=line.shipped_qty,
            short_shipped_qty=line.short_shipped_qty,
            unit_price=line.unit_price,
            currency=line.currency,
            external_line_id=line.external_line_id,
            needs_mapping=line.needs_mapping,
            cost_per_unit_snapshot=line.cost_per_unit_snapshot,
            variation_text=line.variation_text,
            personalised=line.personalised,
            custom_qty=line.custom_qty,
            personalisation=line.product.personalisation if line.product else Personalisation.none,
            external_listing_id=line.external_listing_id,
            substituted_from=(
                _ref(subs_by_new[line.id], subs_by_new[line.id].original_line_id) if line.id in subs_by_new else None
            ),
            substituted_to=[_ref(sub, sub.new_line_id) for sub in subs_by_original.get(line.id, [])],
        )
        for line in order.lines
    ]
    materials_cogs = _materials_cogs(order)
    replacement_parcels = [_serialize_parcel(p) for p in order.replacement_parcels]
    return OrderRead(
        id=order.id,
        platform=order.platform,
        manual_channel=order.manual_channel,
        external_order_id=order.external_order_id,
        status=order.status,
        buyer_name=order.buyer_name,
        buyer_note=order.buyer_note,
        order_placed_at=order.order_placed_at,
        shipped_at=order.shipped_at,
        packed_at=order.packed_at,
        box_label=box_label,
        ship_by_date=order.ship_by_date,
        cancelled_at=order.cancelled_at,
        notes=order.notes,
        created_at=order.created_at,
        updated_at=order.updated_at,
        grand_total=order.grand_total,
        subtotal=order.subtotal,
        shipping_charged=order.shipping_charged,
        shipping_profile_id=order.shipping_profile_id,
        shipping_profile_name=order.shipping_profile.name if order.shipping_profile else None,
        shipping_cost_snapshot=order.shipping_cost_snapshot,
        tax_charged=order.tax_charged,
        vat_charged=order.vat_charged,
        discount_amount=order.discount_amount,
        refunded_amount=order.refunded_amount,
        currency=order.currency,
        payment_fees=order.payment_fees,
        payment_net=order.payment_net,
        payment_status=order.payment_status,
        financials_synced_at=order.financials_synced_at,
        materials_cogs=materials_cogs,
        kitting_cogs=kitting_cogs,
        net_profit=_compute_net_profit(order, materials_cogs, kitting_cogs, replacement),
        cogs_pending=_cogs_pending(order),
        postage_cost_missing=_postage_cost_missing(order, replacement),
        postage_cost_actual=replacement.first_label_amount if replacement is not None else None,
        postage_cost_effective=_effective_postage_cost(order, replacement),
        # Shown whenever there is something to show: a parcel (even one with no postage
        # yet), or an unlinked resend label the user hasn't attached to a parcel.
        replacement_postage=(
            replacement.parcel_postage
            if replacement is not None and (replacement_parcels or replacement.parcel_postage)
            else None
        ),
        replacement_cogs=replacement.items_cogs if replacement is not None else None,
        replacement_parcels_need_review=any(p.needs_review for p in replacement_parcels),
        postage_charges=[PostageChargeRead.model_validate(c) for c in order.postage_charges],
        replacement_parcels=replacement_parcels,
        sync_issue=order.sync_issue,
        pending_marketplace_cancellation=order.pending_marketplace_cancellation,
        needs_box_check=needs_box_check,
        box_check_confirmed_at=order.box_check_confirmed_at,
        tracking_number=order.tracking_number,
        carrier=order.carrier,
        marketplace_shipped_at=order.marketplace_shipped_at,
        lines=lines,
    )


async def _load_substitutions(session: AsyncSession, line_ids: list[int]) -> list[OrderLineSubstitution]:
    """Every substitution's new_line_id belongs to the same order as its original_line_id
    (substitute_line only ever creates the new line on line.order_id) — so filtering by
    original_line_id alone, against the full set of an order/page's own line ids, is
    enough to find every row relevant to them."""
    if not line_ids:
        return []
    result = await session.execute(
        select(OrderLineSubstitution).where(OrderLineSubstitution.original_line_id.in_(line_ids))
    )
    return list(result.scalars())


async def _serialize_one(session: AsyncSession, order: Order) -> OrderRead:
    """_serialize_order for the single-order endpoints, fetching that order's kitting COGS."""
    kitting = await get_kitting_cogs_by_order(session, [order.id])
    substitutions = await _load_substitutions(session, [line.id for line in order.lines])
    replacement = await get_replacement_costs_by_order(session, [order.id])
    box_flags = await box_check.get_box_check_flags(session, [order])
    boxes = await packing.box_labels(session, [order])
    return _serialize_order(
        order,
        kitting.get(order.id),
        substitutions,
        replacement.get(order.id),
        box_flags.get(order.id, False),
        boxes.get(order.id),
    )


# Symbols the search box ignores on both sides of the comparison — the ones that turn up in
# order numbers, SKUs and product names and that nobody reliably remembers to type
# ("HEX-RD" vs "hexrd", "#3141" vs "3141"). Stripped by nested replace() rather than a
# regex so the same expression runs on SQLite (no regexp_replace) and Postgres alike.
_SEARCH_IGNORED_SYMBOLS = "-_#./,:;'\"()[]&+*@ "
_SEARCH_STRIP_RE = re.compile(r"[^0-9a-z]")


def _search_normalise(column):
    """lower(column) with every _SEARCH_IGNORED_SYMBOLS character removed."""
    expr = func.lower(column)
    for ch in _SEARCH_IGNORED_SYMBOLS:
        expr = func.replace(expr, ch, "")
    return expr


def search_needle(q: str | None) -> str | None:
    """The user's term as it's compared: lowercased, letters and digits only. None when
    nothing searchable is left (blank, or just symbols) — no filter applies then."""
    if not q:
        return None
    needle = _SEARCH_STRIP_RE.sub("", q.lower())
    return needle or None


def _order_search_clause(needle: str):
    """Substring match for the orders list's search box, against the things a user has to
    hand when looking for an order: the order number as it's shown in the list (the
    marketplace's external id, or our own id for a manual order), the order's notes, and
    anything identifying an item on it — the raw marketplace SKU on the line (which is all
    an unmapped line has), the catalog product's name and SKU, and the variant's name and
    SKU suffix. Case and _SEARCH_IGNORED_SYMBOLS are ignored on both sides (see
    search_needle). Line matching is an EXISTS so a multi-line order still comes back as
    one row rather than once per matching line."""
    pattern = f"%{needle}%"
    line_match = exists(
        select(OrderLine.id)
        .outerjoin(Product, Product.id == OrderLine.product_id)
        .outerjoin(ProductVariant, ProductVariant.id == OrderLine.variant_id)
        .where(
            OrderLine.order_id == Order.id,
            or_(
                _search_normalise(OrderLine.sku).like(pattern),
                _search_normalise(Product.name).like(pattern),
                _search_normalise(Product.sku).like(pattern),
                _search_normalise(ProductVariant.variant_name).like(pattern),
                _search_normalise(ProductVariant.sku_suffix).like(pattern),
            ),
        )
    )
    return or_(
        _search_normalise(Order.external_order_id).like(pattern),
        cast(Order.id, String).like(pattern),
        _search_normalise(Order.notes).like(pattern),
        line_match,
    )


@router.get("", response_model=OrderPage)
async def list_orders(
    status_filter: str | None = None,
    q: str | None = None,
    needs_box_check: bool = False,
    marketplace_shipped: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
) -> OrderPage:
    # Orders still awaiting shipment are pinned ahead of shipped/cancelled ones regardless of
    # date, so a stale open order can't be pushed onto a later page by a wall of newer shipped
    # orders — the frontend paginates over this ordering and only regroups within a page.
    # Within the awaiting block it's soonest-due-first (the order most urgently needing
    # chasing leads), falling back to oldest-placed-first for orders sharing a due date or
    # missing one entirely (a manual order, or a synced one the marketplace didn't report a
    # ship-by date for) — NULLs sort last, after every real due date, rather than first as
    # if they were most urgent. Within the terminal block it's newest-first. A NULL from the
    # group that a given CASE doesn't target only ever ties against its own group, so
    # cross-dialect NULL sort position doesn't matter for those.
    #
    # "Active" is wider than "not yet shipped": a shipped order with a replacement parcel
    # still waiting to be completed (a sync found a second label — see
    # services/order_parcels) needs attention now, so it joins the awaiting block and the
    # awaiting filter/count rather than sitting a page or two back in Shipped. Its
    # ship_by_date is in the past, which puts it right at the front. It drops back out the
    # moment the parcel is completed or deleted.
    needs_review = exists(
        select(OrderReplacementParcel.id).where(
            OrderReplacementParcel.order_id == Order.id, OrderReplacementParcel.needs_review.is_(True)
        )
    )
    is_active = Order.status.in_((OrderStatus.pending, OrderStatus.allocated)) | needs_review
    is_terminal = ~is_active
    # Within the awaiting block: anything to review, then Packed (ready to post), then awaiting
    # packing, then orders still short of stock.
    stage = case(
        (is_terminal, 0),
        (needs_review, 0),
        ((Order.status == OrderStatus.allocated) & Order.packed_at.is_not(None), 1),
        (Order.status == OrderStatus.allocated, 2),
        else_=3,
    )
    count_query = select(func.count()).select_from(Order)
    query = (
        select(Order)
        .options(
            selectinload(Order.lines).selectinload(OrderLine.product),
            selectinload(Order.lines).selectinload(OrderLine.variant),
            selectinload(Order.shipping_profile),
            selectinload(Order.replacement_parcels)
            .selectinload(OrderReplacementParcel.items)
            .selectinload(OrderReplacementParcelItem.product),
            selectinload(Order.replacement_parcels)
            .selectinload(OrderReplacementParcel.items)
            .selectinload(OrderReplacementParcelItem.variant),
            selectinload(Order.replacement_parcels)
            .selectinload(OrderReplacementParcel.items)
            .selectinload(OrderReplacementParcelItem.material),
            selectinload(Order.replacement_parcels).selectinload(OrderReplacementParcel.charge),
            selectinload(Order.postage_charges),
        )
        .order_by(
            case((is_terminal, 1), else_=0),
            stage,
            case((~is_terminal, Order.ship_by_date)).asc().nulls_last(),
            case((~is_terminal, Order.order_placed_at)).asc(),
            case((is_terminal, Order.order_placed_at)).desc(),
            Order.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )
    if status_filter is not None:
        # "awaiting" is a synthetic status the frontend's tab strip filters on — it has no
        # single OrderStatus of its own, standing in for "not yet shipped or cancelled".
        if status_filter == "awaiting":
            status_clause = is_active
        else:
            try:
                status_clause = Order.status == OrderStatus(status_filter)
            except ValueError:
                raise HTTPException(status_code=422, detail="Invalid status_filter") from None
        count_query = count_query.where(status_clause)
        query = query.where(status_clause)
    needle = search_needle(q)
    if needle is not None:
        search = _order_search_clause(needle)
        count_query = count_query.where(search)
        query = query.where(search)
    if needs_box_check:
        # Resolved up front, not in SQL: which boxes an active order needs comes from each line's
        # kitting BOM. Sized by the number of orders awaiting shipment, which is small.
        box_clause = Order.id.in_(await box_check.order_ids_needing_box_check(session))
        count_query = count_query.where(box_clause)
        query = query.where(box_clause)
    if marketplace_shipped:
        # The marketplace shipped it, StockSmith hasn't: stock still reserved, nothing consumed.
        mismatch = Order.marketplace_shipped_at.is_not(None) & Order.status.in_(box_check.ACTIVE_STATUSES)
        count_query = count_query.where(mismatch)
        query = query.where(mismatch)
    total =await session.scalar(count_query)
    result = await session.execute(query)
    orders = list(result.scalars())
    # One aggregate for the whole page rather than one per order — this endpoint serves up
    # to 200 at a time. See get_kitting_cogs_by_order.
    kitting_by_order = await get_kitting_cogs_by_order(session, [o.id for o in orders])
    substitutions = await _load_substitutions(session, [line.id for o in orders for line in o.lines])
    replacement_by_order = await get_replacement_costs_by_order(session, [o.id for o in orders])
    box_flags = await box_check.get_box_check_flags(session, orders)
    boxes = await packing.box_labels(session, orders)
    return OrderPage(
        items=[
            _serialize_order(
                o,
                kitting_by_order.get(o.id),
                substitutions,
                replacement_by_order.get(o.id),
                box_flags.get(o.id, False),
                boxes.get(o.id),
            )
            for o in orders
        ],
        total=total or 0,
    )


@router.post("/pack", response_model=PackResult)
async def pack_orders(payload: PackRequest, session: AsyncSession = Depends(get_db)) -> PackResult:
    """Mark orders packed, or undo it. Optional: shipping never requires it."""
    done, problems = await packing.set_packed(session, payload.order_ids, payload.packed)
    return PackResult(order_ids=done, problems=problems)


@router.get("/pack-list", response_model=PackListRead)
async def pack_list(
    order_id: list[int] | None = Query(None), session: AsyncSession = Depends(get_db)
) -> PackListRead:
    """The named orders, or with none named every order that is ready to pack."""
    orders, problems = await packing.pack_list(session, order_id)
    return PackListRead(orders=orders, problems=problems)


@router.get("/export")
async def export_orders(session: AsyncSession = Depends(get_db)) -> Response:
    csv_text = await export_orders_csv(session)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=orders.csv"},
    )


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
async def create_order(payload: OrderCreate, session: AsyncSession = Depends(get_db)) -> OrderRead:
    if not payload.lines:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="An order needs at least one line")

    for line in payload.lines:
        if line.variant_id is not None:
            variant = await session.get(ProductVariant, line.variant_id)
            if variant is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail=f"Variant {line.variant_id} not found"
                )
        else:
            product = await session.get(Product, line.product_id)
            if product is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail=f"Product {line.product_id} not found"
                )

    if payload.shipping_profile_id is not None:
        profile = await session.get(ShippingProfile, payload.shipping_profile_id)
        if profile is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Shipping profile {payload.shipping_profile_id} not found"
            )
        # Defaults to the profile's price for the channel the order was keyed under — an
        # "Etsy · keyed by hand" order charges what Etsy charges, which may differ from the
        # manual figure once the profile is linked to Etsy.
        if payload.shipping_charged is not None:
            shipping_charged = payload.shipping_charged
        else:
            channel = payload.manual_channel.value if payload.manual_channel else None
            channel_platform = ListingPlatform(channel) if channel in ("etsy", "ebay") else None
            shipping_charged = resolve_shipping_price_for_platform(profile, channel_platform)
    else:
        profile = None
        shipping_charged = payload.shipping_charged

    has_any_price = any(l.unit_price is not None for l in payload.lines)
    subtotal = (
        sum((Decimal(l.unit_price or 0) * l.ordered_qty for l in payload.lines), Decimal(0)) if has_any_price else None
    )
    grand_total = subtotal + Decimal(shipping_charged or 0) if subtotal is not None else None

    order = Order(
        buyer_name=payload.buyer_name,
        buyer_note=payload.buyer_note,
        notes=payload.notes,
        currency=payload.currency,
        shipping_profile_id=profile.id if profile else None,
        shipping_charged=shipping_charged,
        subtotal=subtotal,
        grand_total=grand_total,
        manual_channel=payload.manual_channel,
    )
    order.lines = []
    for l in payload.lines:
        # A variant-only line needs its product_id derived from the variant so
        # product-based lookups elsewhere have something to resolve against. Cost
        # snapshots are deliberately left unset here — captured at first allocation
        # instead (allocation._allocate_line), not at creation.
        product_id = l.product_id
        if l.variant_id is not None:
            variant = await session.get(ProductVariant, l.variant_id)
            product_id = variant.product_id

        order.lines.append(
            OrderLine(
                product_id=product_id,
                variant_id=l.variant_id,
                ordered_qty=l.ordered_qty,
                unit_price=l.unit_price,
                currency=l.currency,
            )
        )
    session.add(order)
    await session.flush()

    await allocation.allocate_order(session, order, source="order-create")

    await session.commit()
    order = await _get_order_with_lines(session, order.id)
    return await _serialize_one(session, order)


@router.get("/{order_id}", response_model=OrderRead)
async def get_order(order_id: int, session: AsyncSession = Depends(get_db)) -> OrderRead:
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


@router.patch("/{order_id}", response_model=OrderRead)
async def update_order(order_id: int, payload: OrderUpdate, session: AsyncSession = Depends(get_db)) -> OrderRead:
    order = await _get_order_with_lines(session, order_id)
    changed_fields = set(payload.model_dump(exclude_unset=True).keys())

    if order.status == OrderStatus.shipped and changed_fields & {"shipping_profile_id", "shipping_charged"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change shipping once the order has shipped: its cost is already frozen",
        )

    if "shipping_profile_id" in changed_fields and payload.shipping_profile_id is not None:
        profile = await session.get(ShippingProfile, payload.shipping_profile_id)
        if profile is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Shipping profile {payload.shipping_profile_id} not found"
            )

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(order, field, value)

    if "shipping_charged" in changed_fields:
        await _recompute_manual_order_totals(session, order)

    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_order(order_id: int, session: AsyncSession = Depends(get_db)) -> None:
    order = await _get_order_with_lines(session, order_id)
    for line in order.lines:
        if line.allocated_qty > 0 or line.shipped_qty > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot delete an order with allocated or shipped units: cancel it first",
            )
    # Parcels took stock the moment they were recorded; the cascade would erase the
    # record of that without putting anything back (order_parcels.delete_parcel does).
    if order.replacement_parcels:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete an order with replacement parcels: delete the parcels first",
        )
    await demand.push_for_lines(session, order.lines)  # no longer owed
    await session.delete(order)
    await session.commit()


@router.get("/{order_id}/cancellation-preview", response_model=CancellationPreview)
async def cancellation_preview(order_id: int, session: AsyncSession = Depends(get_db)) -> CancellationPreview:
    """Per-line breakdown of what a cancel/return would do — pending (allocated but
    unshipped) qty, shipped qty, and (for shipped lines) the resolved kitting materials
    involved — each with its default disposition, for the frontend to show a real
    scrap/return-to-stock prompt instead of asking blind. See services/returns.py."""
    order = await _get_order_with_lines(session, order_id)
    return await returns.get_cancellation_preview(session, order)


@router.post("/{order_id}/cancel", response_model=OrderRead)
async def cancel_order_endpoint(
    order_id: int, payload: OrderCancelRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    order = await _get_order_with_lines(session, order_id)
    await returns.process_cancellation(session, order, payload.line_decisions, payload.reason)
    await session.commit()
    # After the commit, same as order_sync's own deferred dispatch: resolve_alerts commits
    # on its own and must not happen mid-transaction with the cancellation write above.
    await resolve_order_cancellation_pending_alert(session, order_id)
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


@router.post("/{order_id}/ship", response_model=OrderRead)
async def ship_order_endpoint(order_id: int, session: AsyncSession = Depends(get_db)) -> OrderRead:
    order = await _get_order_with_lines(session, order_id)
    await allocation.ship_order(session, order)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


@router.post("/{order_id}/allocate", response_model=OrderRead)
async def allocate_order_endpoint(order_id: int, session: AsyncSession = Depends(get_db)) -> OrderRead:
    """Re-runs allocation against current free stock — the only way to grant newly
    available stock to an order that's already past creation (a manual stock
    adjustment, or a sync that flagged sync_issue for lack of allocation, don't
    retrigger allocation on their own). Safe to call repeatedly: allocate_order only
    ever tops lines up toward ordered_qty and is a no-op once nothing's left to grant."""
    order = await _get_order_with_lines(session, order_id)
    if order.status in (OrderStatus.shipped, OrderStatus.cancelled):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Cannot allocate a {order.status.value} order"
        )
    await allocation.allocate_order(session, order, source="manual")
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


@router.patch("/lines/{line_id}", response_model=OrderRead)
async def update_line_qty(
    line_id: int, payload: OrderLineQtyUpdate, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    line = await _get_line(session, line_id)
    releasing = line.allocated_qty + line.short_shipped_qty - payload.ordered_qty
    if releasing > 0 and allocation.custom_units_released(line, releasing):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That would drop personalised units: reassign or unassign them first",
        )
    await allocation.apply_ordered_qty_change(session, line, payload.ordered_qty)
    order = await session.get(Order, line.order_id)
    if order is not None:
        await _recompute_manual_order_totals(session, order)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.post("/lines/{line_id}/unassign", response_model=OrderRead)
async def unassign_line(
    line_id: int, payload: UnassignRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    line = await _get_line(session, line_id)
    if payload.back_to_stock:
        product = await session.get(Product, line.product_id) if line.product_id else None
        if product is None or product.personalisation == Personalisation.required:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="This product is never held as stock"
            )
    await allocation.deallocate_line(session, line, payload.qty, keep_custom=payload.back_to_stock)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.get("/build-targets/{product_id}", response_model=list[BuildTarget])
async def build_targets(
    product_id: int, variant_id: int | None = None, session: AsyncSession = Depends(get_db)
) -> list[BuildTarget]:
    """Open lines waiting for a personalised unit: what "Build for" and "Reassign" offer."""
    return await order_personalisation.list_build_targets(session, product_id, variant_id)


@router.patch("/lines/{line_id}/personalised", response_model=OrderRead)
async def set_line_personalised(
    line_id: int, payload: SetPersonalisedRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    line = await _get_line(session, line_id)
    await order_personalisation.set_personalised(session, line, payload.personalised)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.post("/lines/{line_id}/personalise", response_model=OrderRead)
async def personalise_line(
    line_id: int, payload: DeallocateRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    """Takes finished blank units from stock and makes them this line's personalised ones."""
    line = await _get_line(session, line_id)
    await order_personalisation.personalise_from_stock(session, line, payload.qty)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.post("/lines/{line_id}/reassign", response_model=OrderRead)
async def reassign_line(
    line_id: int, payload: ReassignRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    line = await _get_line(session, line_id)
    target = await _get_line(session, payload.target_line_id)
    await order_personalisation.reassign(session, line, target, payload.qty)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.get("/lines/{line_id}/build-preview", response_model=LineBuildPreview)
async def build_preview(line_id: int, session: AsyncSession = Depends(get_db)) -> LineBuildPreview:
    """What "Build and allocate" would suggest for this line: the shortfall, what's already
    free on the shelf, and so how many units to build (shortfall minus free stock)."""
    line = await _get_line(session, line_id)
    p = await order_line_build.preview(session, line)
    return LineBuildPreview(**p.__dict__)


@router.post("/lines/{line_id}/build-and-allocate", response_model=OrderRead)
async def build_and_allocate_line(
    line_id: int, payload: BuildAndAllocateRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    """Builds the product and allocates it to this one line, in a single transaction. Does not
    ship: see services/order_line_build.py."""
    line = await _get_line(session, line_id)
    await order_line_build.build_and_allocate(session, line, payload.qty_built, payload.qty_failed, payload.notes)
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.post("/lines/{line_id}/correct-shipped", response_model=OrderRead)
async def correct_shipped_line(
    line_id: int, payload: DeallocateRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    """Lowers a line's shipped quantity by `qty` and returns those units to stock — for an
    order that was marked shipped with more than physically went out."""
    line = await _get_line(session, line_id)
    await allocation.correct_shipped_qty(session, line, payload.qty)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.post("/lines/{line_id}/substitute", response_model=OrderRead)
async def substitute_line(
    line_id: int, payload: SubstituteLineRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    line = await _get_line(session, line_id)
    new_line = await order_substitution.substitute_line(
        session, line, payload.variant_id, payload.qty, payload.reason, product_id=payload.product_id
    )
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, new_line.order_id))


@router.post("/substitutions/{substitution_id}/undo", response_model=OrderRead)
async def undo_substitution(substitution_id: int, session: AsyncSession = Depends(get_db)) -> OrderRead:
    substitution = await session.get(OrderLineSubstitution, substitution_id)
    if substitution is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Substitution not found")
    original_line = await _get_line(session, substitution.original_line_id)
    await order_substitution.undo_substitution(session, substitution)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, original_line.order_id))


@router.post("/lines/{line_id}/map-sku", response_model=OrderRead)
async def map_sku(line_id: int, payload: MapSkuRequest, session: AsyncSession = Depends(get_db)) -> OrderRead:
    line = await _get_line(session, line_id)
    if not line.needs_mapping:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Line does not need mapping")

    order = await session.get(Order, line.order_id)

    if payload.variant_id is not None:
        variant = await session.get(ProductVariant, payload.variant_id)
        if variant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Variant not found")
        line.variant_id = payload.variant_id
        line.product_id = variant.product_id
    else:
        product = await session.get(Product, payload.product_id)
        if product is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
        line.product_id = payload.product_id
        line.variant_id = None

    line.needs_mapping = False
    await session.flush()

    if order.platform is not None and line.sku:
        await _remember_sku(session, order.platform, line.sku, line.product_id, line.variant_id)

    await allocation.allocate_order(session, order, source="map-sku")

    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.post(
    "/lines/{line_id}/create-product-and-map", response_model=OrderRead, status_code=status.HTTP_201_CREATED
)
async def create_product_and_map(
    line_id: int, payload: CreateProductAndMapRequest, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    """Creates a brand-new Product for an unrecognized order line and maps the line to
    it in one step — for when "assign to an existing product" isn't the right fix
    because this SKU genuinely isn't in StockSmith yet."""
    line = await _get_line(session, line_id)
    if not line.needs_mapping:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Line does not need mapping")

    order = await session.get(Order, line.order_id)

    product = Product(name=payload.name)
    session.add(product)
    await session.flush()  # assigns product.id without a second commit round-trip
    product.sku = payload.sku or line.sku or f"SKU-{product.id:04d}"
    await apply_default_kitting_bom(session, product.id)

    line.product_id = product.id
    line.variant_id = None
    line.needs_mapping = False
    await session.flush()

    await allocation.allocate_order(session, order, source="create-product-and-map")

    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, line.order_id))


@router.post("/{order_id}/replacement-parcels", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
async def create_replacement_parcel(
    order_id: int, payload: ReplacementParcelCreate, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    """Records a parcel that has already been sent — stock leaves and costs freeze on the
    spot (see order_parcels.create_manual_parcel). Returns the whole order, like every
    other order mutation, so the client's single refetch covers the new profit figures."""
    order = await _get_order_with_lines(session, order_id)
    await order_parcels.create_manual_parcel(session, order, payload)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


async def _get_parcel(session: AsyncSession, parcel_id: int) -> OrderReplacementParcel:
    result = await session.execute(
        select(OrderReplacementParcel)
        .where(OrderReplacementParcel.id == parcel_id)
        .options(selectinload(OrderReplacementParcel.items))
    )
    parcel = result.scalar_one_or_none()
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Replacement parcel not found")
    return parcel


@router.patch("/replacement-parcels/{parcel_id}", response_model=OrderRead)
async def update_replacement_parcel(
    parcel_id: int, payload: ReplacementParcelUpdate, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    """Metadata only (reason, postage, tracking, notes, needs_review, which label it's
    linked to). Items aren't editable — delete and re-record."""
    parcel = await _get_parcel(session, parcel_id)
    await order_parcels.update_parcel(session, parcel, payload)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, parcel.order_id))


@router.delete("/replacement-parcels/{parcel_id}", response_model=OrderRead)
async def delete_replacement_parcel(parcel_id: int, session: AsyncSession = Depends(get_db)) -> OrderRead:
    """Restocks every item and unlinks (never deletes) any marketplace label."""
    parcel = await _get_parcel(session, parcel_id)
    order_id = parcel.order_id
    await order_parcels.delete_parcel(session, parcel)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


@router.get("/{order_id}/kitting-overrides", response_model=OrderKittingSummary)
async def get_kitting_overrides(order_id: int, session: AsyncSession = Depends(get_db)) -> OrderKittingSummary:
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return await get_order_kitting_summary(session, order_id)


@router.put("/{order_id}/kitting-overrides", response_model=OrderKittingSummary)
async def replace_kitting_overrides(
    order_id: int, payload: list[OrderKittingOverrideLine], session: AsyncSession = Depends(get_db)
) -> OrderKittingSummary:
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    for line in payload:
        if line.material_id == line.replaces_material_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Material {line.material_id} cannot substitute itself",
            )

    await session.execute(delete(OrderKittingOverride).where(OrderKittingOverride.order_id == order_id))
    overrides = [
        OrderKittingOverride(
            order_id=order_id,
            material_id=l.material_id,
            qty_required=l.qty_required,
            replaces_material_id=l.replaces_material_id,
        )
        for l in payload
    ]
    session.add_all(overrides)
    await session.flush()

    await reconcile_order_kitting(session, order)
    await session.commit()

    return await get_order_kitting_summary(session, order_id)


@router.get("/{order_id}/box-check", response_model=BoxCheckRead)
async def get_order_box_check(order_id: int, session: AsyncSession = Depends(get_db)) -> BoxCheckRead:
    order = await _get_order_with_lines(session, order_id)
    return await box_check.get_box_check(session, order)


@router.post("/{order_id}/box-check/preview", response_model=BoxCheckPreview)
async def preview_order_box_check(
    order_id: int, payload: BoxCheckConfirm, session: AsyncSession = Depends(get_db)
) -> BoxCheckPreview:
    """What confirming these boxes would do — stock moved, packaging cost, net profit — without
    saving anything."""
    order = await _get_order_with_lines(session, order_id)
    return await box_check.preview_box_change(session, order, payload)


@router.put("/{order_id}/box-check", response_model=OrderRead)
async def confirm_order_box_check(
    order_id: int, payload: BoxCheckConfirm, session: AsyncSession = Depends(get_db)
) -> OrderRead:
    """Before shipping this unblocks the order; once shipped it corrects the order's packaging
    and stock to the boxes actually used. Returns the whole order so the client's one refetch
    covers the new profit figures."""
    order = await _get_order_with_lines(session, order_id)
    await box_check.confirm_boxes(session, order, payload)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))


@router.post("/{order_id}/box-check/reviewed", response_model=OrderRead)
async def mark_order_box_check_reviewed(order_id: int, session: AsyncSession = Depends(get_db)) -> OrderRead:
    """A shipped order whose boxes were right as recorded: clears it from the needs-check list."""
    order = await _get_order_with_lines(session, order_id)
    await box_check.mark_reviewed(session, order)
    await session.commit()
    return await _serialize_one(session, await _get_order_with_lines(session, order_id))
