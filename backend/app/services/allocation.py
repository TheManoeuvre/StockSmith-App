from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.allocation_event import AllocationEvent, AllocationEventType
from app.models.notification import NotificationCategory
from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Product
from app.models.product_stock_event import ProductStockEventType
from app.models.shipping_profile import ShippingProfile
from app.models.variant import ProductVariant
from app.services import box_check, demand, listing_push, personalisation
from app.services.kitting import auto_apply_multiunit_kitting_override, reconcile_order_kitting
from app.services.notifications import resolve_alerts
from app.services.order_costs import compute_line_cost_snapshot, default_order_shipping_profile
from app.services.shipping_profiles import resolve_shipping_cost_for_platform
from app.services.stock_events import record_stock_event

"""Core allocation engine: every stock-reservation state change for an order flows
through here. Functions always re-query related rows via explicit select() rather than
touching ORM relationship attributes lazily. AsyncSession relationships raise
MissingGreenlet if accessed without eager-loading, a bug class this project has hit
repeatedly elsewhere, so this module sidesteps it entirely by never relying on lazy
attribute access."""


async def _get_lines(session: AsyncSession, order_id: int) -> list[OrderLine]:
    result = await session.execute(select(OrderLine).where(OrderLine.order_id == order_id))
    return list(result.scalars())


async def _get_stock_owner(session: AsyncSession, line: OrderLine) -> Product | ProductVariant | None:
    if line.variant_id is not None:
        return await session.get(ProductVariant, line.variant_id)
    if line.product_id is not None:
        return await session.get(Product, line.product_id)
    return None


async def _recompute_order_status(session: AsyncSession, order: Order) -> None:
    if order.status == OrderStatus.cancelled:
        return
    lines = await _get_lines(session, order.id)
    if not lines:
        return
    previous_status = order.status
    total_ordered = sum(l.ordered_qty for l in lines)
    total_shipped = sum(l.shipped_qty + l.short_shipped_qty for l in lines)
    if total_shipped >= total_ordered:
        order.status = OrderStatus.shipped
    elif all(l.allocated_qty + l.short_shipped_qty >= l.ordered_qty for l in lines):
        order.status = OrderStatus.allocated
    else:
        order.status = OrderStatus.pending

    if previous_status == OrderStatus.pending and order.status != OrderStatus.pending:
        # The order just became fully allocatable — any "can't be fully allocated" alert
        # raised against it while it was short is no longer true, so it shouldn't sit
        # unread waiting for someone to dismiss it by hand.
        await resolve_alerts(
            session,
            category=NotificationCategory.order_unfulfillable,
            related_entity_type="order",
            related_entity_id=order.id,
        )


async def _allocate_line(
    session: AsyncSession, line: OrderLine, source: str, custom_qty: int | None = None
) -> int:
    """Allocates as much as possible to a single line from current free stock (current_stock
    minus what's already allocated). Returns the qty actually granted.

    A line that needs a unit of its own (services/personalisation) gets nothing unless
    custom_qty says how many units were built or personalised for it."""
    owner = await _get_stock_owner(session, line)
    if owner is None:
        return 0
    need = line.ordered_qty - line.allocated_qty - line.short_shipped_qty
    if need <= 0:
        return 0
    if custom_qty is None:
        if await personalisation.is_custom_line(session, line):
            return 0
    else:
        need = min(need, custom_qty)
    free = owner.current_stock - owner.allocated_qty
    take = min(need, free)
    if take <= 0:
        return 0
    if custom_qty is not None:
        line.custom_qty += take
    line.allocated_qty += take
    owner.allocated_qty += take
    if line.cost_per_unit_snapshot is None:
        # First allocation is when COGS actually gets captured — see OrderLine's own
        # docstring for why this moved off line-creation time (a synced order could
        # otherwise freeze a stale/zero material cost from before its first real
        # purchase or BOM entry landed).
        #
        # A product with no build BOM at all resolves to None and so re-attempts this on
        # every subsequent allocation. Harmless — the computation is idempotent and returns
        # None again — and identical to how a line with no BOM behaved before packaging
        # moved off this snapshot.
        line.cost_per_unit_snapshot = await compute_line_cost_snapshot(
            session, line.product_id, line.variant_id
        )
    listing_push.enqueue_for_owner(owner)  # now allocated ⇒ less of it is sellable elsewhere
    event_type = AllocationEventType.auto_allocate if source.startswith("build#") else AllocationEventType.allocate
    session.add(
        AllocationEvent(
            order_line_id=line.id,
            product_id=line.product_id,
            variant_id=line.variant_id,
            event_type=event_type,
            qty=take,
            source=source,
        )
    )
    return take


async def allocate_order(session: AsyncSession, order: Order, source: str = "order-create") -> None:
    """Allocates every unmapped line on the order as far as current free stock allows."""
    lines = await _get_lines(session, order.id)
    for line in lines:
        if line.needs_mapping:
            continue
        await _allocate_line(session, line, source)
    await _recompute_order_status(session, order)
    # Every caller of this function has just changed which products the order's lines point
    # at — a sync importing them, map_sku/create_product_and_map attaching one to a line
    # that had none, order creation, the manual /allocate endpoint — so this is the one
    # place worth re-resolving the order's shipping profile from them. See
    # order_costs.default_order_shipping_profile for why doing it per-caller failed.
    await default_order_shipping_profile(session, order)
    await auto_apply_multiunit_kitting_override(session, order)
    await reconcile_order_kitting(session, order)
    # Anything still waiting is now owed, which lowers what else can be offered for sale.
    await demand.push_for_lines(
        session, [l for l in lines if l.allocated_qty + l.short_shipped_qty < l.ordered_qty]
    )


async def auto_allocate_after_build(
    session: AsyncSession, product_id: int, variant_id: int | None, source: str
) -> None:
    """FIFO: grants newly-built free stock to the oldest pending/partial order lines for
    this exact product/variant, oldest order first. Called from create_build in the same
    transaction as the qty_built increment, so build+allocation are atomic."""
    stmt = (
        select(OrderLine)
        .join(Order, OrderLine.order_id == Order.id)
        .where(
            OrderLine.product_id == product_id,
            OrderLine.variant_id == variant_id,
            OrderLine.allocated_qty + OrderLine.short_shipped_qty < OrderLine.ordered_qty,
            OrderLine.needs_mapping.is_(False),
            Order.status.in_([OrderStatus.pending, OrderStatus.allocated]),
            # An order the marketplace has reported as cancelled — or whose payment has
            # been reversed (see order_sync._reconcile_status) — is awaiting a human
            # decision and must not quietly acquire stock in the meantime. Without this,
            # such an order still reads as `pending`, so the next build of any product on
            # it would allocate to it from this path, bypassing the sync gate entirely.
            Order.pending_marketplace_cancellation.is_(False),
        )
        .order_by(Order.order_placed_at, Order.id)
    )
    lines = list((await session.execute(stmt)).scalars())

    touched_order_ids: set[int] = set()
    for line in lines:
        granted = await _allocate_line(session, line, source)
        if granted > 0:
            touched_order_ids.add(line.order_id)

    for order_id in touched_order_ids:
        order = await session.get(Order, order_id)
        if order is not None:
            await finish_allocation(session, order)


async def finish_allocation(session: AsyncSession, order: Order) -> None:
    await _recompute_order_status(session, order)
    # Same one-box-per-parcel default allocate_order applies, and for the same
    # reason: reconcile_order_kitting below turns whatever overrides exist right
    # now into physical consumption, so an order that reaches ship time without
    # one consumes a box PER UNIT. This path is how that happened in practice —
    # a multi-unit order whose packaging BOM (or extra units) arrived after its
    # last allocate_order, then got its stock from a build, shipped having
    # consumed 3 boxes and 3 labels for a single parcel. Insert-only and keyed on
    # "no existing override", so calling it here can't overwrite a genuinely
    # multi-box quantity the user set by hand.
    await auto_apply_multiunit_kitting_override(session, order)
    await reconcile_order_kitting(session, order)


async def get_line_free_stock(session: AsyncSession, line: OrderLine) -> int:
    """Units of this line's product/variant that are on the shelf and not yet spoken for."""
    owner = await _get_stock_owner(session, line)
    if owner is None:
        return 0
    return max(0, owner.current_stock - owner.allocated_qty)


async def allocate_line(
    session: AsyncSession, line: OrderLine, source: str, custom_qty: int | None = None
) -> int:
    """Allocates free stock to this one line only (allocate_order does every line). Returns the
    qty granted. Used by "build and allocate", where the person chose this row specifically."""
    granted = await _allocate_line(session, line, source, custom_qty)
    order = await session.get(Order, line.order_id)
    if order is not None:
        await finish_allocation(session, order)
    return granted


def custom_units_released(line: OrderLine, qty: int) -> int:
    """How many custom units releasing `qty` from this line would touch: blank ones go first."""
    blank = line.allocated_qty - line.shipped_qty - line.custom_qty
    return max(0, qty - max(0, blank))


async def deallocate_line(
    session: AsyncSession,
    line: OrderLine,
    qty: int,
    *,
    keep_custom: bool = False,
    reason: str | None = None,
) -> None:
    """Manual unassign — releases up to `qty` allocated-but-not-yet-shipped units from a
    single line back to free stock, without touching the rest of the order.

    Custom units are written off as they are released, unless keep_custom says they were
    never actually personalised and go back to blank stock."""
    available = line.allocated_qty - line.shipped_qty
    if qty <= 0 or qty > available:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot unassign {qty}, only {available} allocated-but-unshipped",
        )
    owner = await _get_stock_owner(session, line)
    custom = custom_units_released(line, qty)
    line.custom_qty -= custom
    line.allocated_qty -= qty
    if owner is not None:
        owner.allocated_qty -= qty
        listing_push.enqueue_for_owner(owner)  # deallocated ⇒ sellable again
        if not keep_custom:
            await personalisation.write_off(
                session, owner, line, custom, reason or f"Order #{line.order_id}: personalised units written off"
            )
    session.add(
        AllocationEvent(
            order_line_id=line.id,
            product_id=line.product_id,
            variant_id=line.variant_id,
            event_type=AllocationEventType.deallocate,
            qty=qty,
            source="manual",
        )
    )
    order = await session.get(Order, line.order_id)
    if order is not None:
        await _recompute_order_status(session, order)
        await reconcile_order_kitting(session, order)
    await demand.push_for_lines(session, [line])


async def ship_line(session: AsyncSession, line: OrderLine, qty: int) -> None:
    """The only place current_stock is ever decremented — shipped units and their
    allocation both physically leave the building."""
    available = line.allocated_qty - line.shipped_qty
    if qty <= 0 or qty > available:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot ship {qty}, only {available} allocated-but-unshipped",
        )
    owner = await _get_stock_owner(session, line)
    line.shipped_qty += qty
    line.custom_qty -= min(line.custom_qty, qty)
    if owner is not None:
        owner.current_stock -= qty
        owner.allocated_qty -= qty
        # No listing_push trigger here, deliberately — current_stock and allocated_qty
        # both drop by the same qty, so free_stock (and therefore max_sellable) is
        # numerically unchanged by shipping itself. Any real max_sellable change from a
        # ship event comes from packaging material consumption, which reconcile_order_
        # kitting below triggers via recompute_material's own listing_push hook.
        record_stock_event(
            session,
            product_id=line.product_id,
            variant_id=line.variant_id,
            event_type=ProductStockEventType.order_fulfillment,
            qty_delta=-qty,
            running_balance=owner.current_stock,
            reason=f"Order #{line.order_id} shipped",
            source_order_line_id=line.id,
        )
    session.add(
        AllocationEvent(
            order_line_id=line.id,
            product_id=line.product_id,
            variant_id=line.variant_id,
            event_type=AllocationEventType.ship,
            qty=qty,
            source="manual",
        )
    )


async def correct_shipped_qty(session: AsyncSession, line: OrderLine, qty: int) -> None:
    """Records that `qty` units of a line marked shipped never actually left (a customer
    got 1 of 2). The units come out of shipped_qty and allocated_qty, go back into
    current_stock, and are tracked as short_shipped_qty so the line still reads as fully
    fulfilled: ordered_qty is untouched (the buyer bought them; the missing units go out
    as a replacement parcel), the order stays shipped, and nothing re-allocates them.

    Cost of goods follows shipped_qty, so the original shipment is costed for what it
    really contained. Packaging is deliberately not touched (see reconcile_order_kitting:
    the parcel did go out, in its box)."""
    if qty <= 0 or qty > line.shipped_qty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot correct {qty}, only {line.shipped_qty} marked shipped",
        )
    owner = await _get_stock_owner(session, line)
    line.shipped_qty -= qty
    line.allocated_qty -= qty
    line.short_shipped_qty += qty
    if owner is not None:
        owner.current_stock += qty
        listing_push.enqueue_for_owner(owner)  # stock went up ⇒ sellable again
        record_stock_event(
            session,
            product_id=line.product_id,
            variant_id=line.variant_id,
            event_type=ProductStockEventType.adjustment,
            qty_delta=qty,
            running_balance=owner.current_stock,
            reason=f"Order #{line.order_id}: {qty} marked shipped but never sent",
            source_order_line_id=line.id,
        )
    await session.flush()
    order = await session.get(Order, line.order_id)
    if order is not None:
        await _recompute_order_status(session, order)


async def ship_order(session: AsyncSession, order: Order) -> None:
    if order.status == OrderStatus.cancelled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot ship a cancelled order")

    # Held until a person confirms which parcel box was used — see services/box_check.py. Placed
    # here because every ship path (the Ship button and the marketplace sync) goes through this
    # function. Raised before any line ships so nothing is half-applied.
    await box_check.assert_can_ship(session, order)

    lines = await _get_lines(session, order.id)
    shippable = [(line, line.allocated_qty - line.shipped_qty) for line in lines]
    shippable = [(line, qty) for line, qty in shippable if qty > 0]
    if not shippable:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No allocated units to ship")

    for line, qty in shippable:
        await ship_line(session, line, qty)

    order.shipped_at = datetime.now(timezone.utc)
    await _recompute_order_status(session, order)
    if order.status == OrderStatus.shipped:
        # shipped_qty only ever changes here, via ship_line above — so this is the one
        # place an order can actually become fully shipped, whether that happened via a
        # manual "Ship allocated units" click or a sync's own reconciliation. Either way,
        # any earlier sync_issue (order_sync._reconcile_status — "Etsy shows this shipped
        # but nothing's allocated") no longer applies once we've genuinely shipped it.
        order.sync_issue = None
    await reconcile_order_kitting(session, order)

    # Freeze the shipping profile's cost onto the order exactly once — on whichever
    # ship_order call first ships anything — so a shipped order's cost/profit doesn't
    # drift if the profile's cost changes later. Deliberately at ship time (unlike the
    # build/kitting cost snapshots on OrderLine, which freeze at line-creation time).
    if order.shipping_profile_id is not None and order.shipping_cost_snapshot is None:
        profile = await session.get(ShippingProfile, order.shipping_profile_id)
        if profile is not None:
            order.shipping_cost_snapshot = resolve_shipping_cost_for_platform(profile, order.platform)


async def apply_ordered_qty_change(
    session: AsyncSession, line: OrderLine, new_ordered_qty: int, *, allow_zero: bool = False
) -> None:
    """Mirrors Purchase's rule that mutating a line while the order is in an effectful
    state re-fires that effect: lowering ordered_qty below what's already allocated
    deallocates the difference first; raising it just leaves the extra as unallocated
    demand for the next allocate/auto-allocate pass to pick up.

    allow_zero exists for services/order_substitution.py's whole-line case, which shrinks
    a line to 0 rather than deleting it (see OrderLine's own docstring for why) — every
    other caller keeps the "a line is either removed or has positive demand" rule."""
    if new_ordered_qty < 0 or (new_ordered_qty == 0 and not allow_zero):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ordered_qty must be positive")
    if new_ordered_qty < line.shipped_qty + line.short_shipped_qty:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="ordered_qty cannot be less than what's already shipped"
        )
    if new_ordered_qty < line.allocated_qty + line.short_shipped_qty:
        await deallocate_line(session, line, line.allocated_qty + line.short_shipped_qty - new_ordered_qty)
    line.ordered_qty = new_ordered_qty
    await demand.push_for_lines(session, [line])
    order = await session.get(Order, line.order_id)
    if order is not None:
        await _recompute_order_status(session, order)
