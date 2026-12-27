"""Where stock that has just arrived should go (docs/plan-location-top-ups.md).

Closest to the end first: Awaiting Orders gets what open orders want, then the item's usual
place up to its limit, then whatever that place is topped up from. The user sees the split and
confirms it.

An item kept in one place has already had arriving stock added there by placement_hooks, so the
split is a target for the arrived amount, and applying it may move some of that back out.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.allocation_event import AllocationEvent
from app.models.location import Location, PlacementEventKind, StockPlacement
from app.models.material import Material
from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Product, ProductMaterial
from app.models.variant import ProductVariant
from app.services import locations as locs
from app.services import placements
from app.services.buildability import get_resolved_variant_bom
from app.services.kitting import _compute_kitting_requirement
from app.services.placement_hooks import ItemRef

ZERO = Decimal(0)


@dataclass
class Arrival:
    ref: ItemRef
    qty: Decimal
    build_id: int | None = None
    for_orders: Decimal | None = None


@dataclass
class SplitRow:
    location_id: int | None
    qty: Decimal
    kind: str  # "awaiting" | "usual" | "overflow"


@dataclass
class Split:
    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    unit: str
    qty: Decimal
    rows: list[SplitRow]
    ask: bool
    unplaced_item: bool


@dataclass
class Surplus:
    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    unit: str
    location_id: int
    qty: Decimal


# --- What orders want -----------------------------------------------------------------------


async def _open_lines(session: AsyncSession) -> list[OrderLine]:
    return list(
        (
            await session.scalars(
                select(OrderLine)
                .join(Order, OrderLine.order_id == Order.id)
                .where(
                    Order.status.in_([OrderStatus.pending, OrderStatus.allocated]),
                    Order.pending_marketplace_cancellation.is_(False),
                    OrderLine.needs_mapping.is_(False),
                    OrderLine.product_id.is_not(None),
                )
            )
        ).all()
    )


def _short(line: OrderLine) -> int:
    return max(0, line.ordered_qty - line.allocated_qty - line.short_shipped_qty)


async def _owner(session: AsyncSession, product_id: int, variant_id: int | None):
    if variant_id is not None:
        return await session.get(ProductVariant, variant_id)
    return await session.get(Product, product_id)


async def _material_demand(session: AsyncSession, material_id: int) -> tuple[Decimal, Decimal]:
    """(recipe materials needed to build what orders are short of, packaging not yet reserved)."""
    lines = await _open_lines(session)
    short: dict[tuple, int] = {}
    for line in lines:
        if _short(line):
            key = (line.product_id, line.variant_id)
            short[key] = short.get(key, 0) + _short(line)

    recipe = ZERO
    for (product_id, variant_id), units in short.items():
        owner = await _owner(session, product_id, variant_id)
        if owner is None:
            continue
        units = max(0, units - max(0, owner.current_stock - owner.allocated_qty))  # free stock needs no build
        if variant_id is not None:
            bom = await get_resolved_variant_bom(session, product_id, variant_id)
        else:
            bom = (
                await session.scalars(select(ProductMaterial).where(ProductMaterial.product_id == product_id))
            ).all()
        recipe += sum((Decimal(str(b.qty_required)) * units for b in bom if b.material_id == material_id), ZERO)

    packaging = ZERO
    by_order: dict[int, list[OrderLine]] = {}
    for line in lines:
        by_order.setdefault(line.order_id, []).append(line)
    for order_id, order_lines in by_order.items():
        needed = await _compute_kitting_requirement(
            session, order_id, order_lines, lambda l: l.ordered_qty - l.shipped_qty - l.short_shipped_qty
        )
        packaging += Decimal(needed.get(material_id, 0))
    return recipe, packaging


async def _held_awaiting(session: AsyncSession, ref: ItemRef) -> Decimal:
    awaiting = await placements.awaiting_ids(session)
    return sum(
        (Decimal(r.qty or 0) for r in await placements.item_placements(session, ref) if r.location_id in awaiting),
        ZERO,
    )


async def _wanted(session: AsyncSession, arrival: Arrival) -> Decimal:
    """How much of this arrival orders want set aside."""
    ref = arrival.ref
    if arrival.for_orders is not None:
        return max(ZERO, arrival.for_orders)
    if arrival.build_id is not None:
        claimed = await session.scalar(
            select(func.coalesce(func.sum(AllocationEvent.qty), 0)).where(
                AllocationEvent.source == f"build#{arrival.build_id}"
            )
        )
        return Decimal(claimed)
    held = await _held_awaiting(session, ref)
    if ref.material_id is not None:
        material = await session.get(Material, ref.material_id)
        recipe, packaging = await _material_demand(session, ref.material_id)
        had = Decimal(material.current_qty or 0) - arrival.qty
        reserved = Decimal(material.allocated_qty or 0)
        # Only what the stock already on hand couldn't cover.
        return max(ZERO, max(ZERO, recipe - max(ZERO, had - reserved)) + max(ZERO, packaging - reserved) - held)
    owner = await _owner(session, ref.product_id, ref.variant_id)
    short = sum(
        _short(l) for l in await _open_lines(session) if (l.product_id, l.variant_id) == (ref.product_id, ref.variant_id)
    )
    spare_there = max(ZERO, held - Decimal(owner.allocated_qty))
    return max(ZERO, Decimal(short) - spare_there)


# --- Planning -------------------------------------------------------------------------------


@dataclass
class _Where:
    usual: int | None
    followed: Decimal  # of the arrival, already added to the usual place
    pool: Decimal  # how much there is to share out
    kept: list[StockPlacement]


async def _where(session: AsyncSession, arrival: Arrival, total: Decimal) -> _Where:
    rows = await placements.item_placements(session, arrival.ref)
    kept = await placements.kept_placements(session, arrival.ref)
    unassigned = max(ZERO, total - sum((Decimal(r.qty or 0) for r in rows), ZERO))
    primary = next((r for r in kept if r.is_primary), kept[0] if kept else None)
    usual = primary.location_id if primary else None
    followed = ZERO
    if len(kept) == 1:
        followed = min(Decimal(kept[0].qty or 0), max(ZERO, arrival.qty - unassigned))
    if usual is None and arrival.ref.variant_id is not None:
        product = await session.get(Product, arrival.ref.product_id)
        usual = product.default_location_id
    return _Where(usual, followed, min(arrival.qty, unassigned + followed), kept)


async def _has_user_locations(session: AsyncSession) -> bool:
    return (
        await session.scalar(
            select(Location.id)
            .where(Location.archived_at.is_(None), Location.is_awaiting_orders.is_(False))
            .limit(1)
        )
    ) is not None


async def preview(session: AsyncSession, items: list[Arrival]) -> list[Split]:
    if not await _has_user_locations(session):
        return []
    out: list[Split] = []
    for arrival in items:
        item = await placements.resolve_item(session, arrival.ref)
        where = await _where(session, arrival, item.total)
        if where.pool <= 0:
            continue
        rows: list[SplitRow] = []
        rest = where.pool

        aside = min(rest, await _wanted(session, arrival))
        if item.whole_numbers:
            aside = aside.to_integral_value()
        if aside > 0:
            location = await locs.awaiting_orders_location(session)
            rows.append(SplitRow(location.id, aside, "awaiting"))
            rest -= aside

        # The usual place, then up its chain of top-up sources. A loop in the chain stops it.
        location_id, seen, kind = where.usual, set(), "usual"
        while location_id is not None and location_id not in seen and rest > 0:
            seen.add(location_id)
            limit = await placements.limit_for(session, arrival.ref, location_id)
            take = rest
            if limit is not None:
                held = next((Decimal(r.qty or 0) for r in where.kept if r.location_id == location_id), ZERO)
                if location_id == where.usual:
                    held -= where.followed
                take = min(rest, max(ZERO, Decimal(limit.max_qty) - held))
            if take > 0:
                rows.append(SplitRow(location_id, take, kind))
                rest -= take
            location_id, kind = (limit.source_location_id if limit else None), "overflow"

        opted_out = (await placements.stored_in(session, arrival.ref)).ask_to_put_away is False
        in_usual = sum((r.qty for r in rows if r.location_id == where.usual), ZERO)
        if aside > 0:
            ask = True
        elif not where.kept and where.usual is None:
            ask = not opted_out
        else:
            # Silent only when the stock has already gone exactly where it should.
            ask = len(where.kept) != 1 or in_usual != where.followed or where.followed != where.pool
        if not rows:
            rows.append(SplitRow(None, rest, "usual"))
        out.append(
            Split(
                arrival.ref.material_id,
                arrival.ref.product_id,
                arrival.ref.variant_id,
                item.name,
                item.unit,
                where.pool,
                rows,
                ask,
                not where.kept,
            )
        )
    await session.commit()  # keeps Awaiting Orders if this is the first time it was needed
    return out


async def apply(session: AsyncSession, items: list[tuple[Arrival, list[tuple[int, Decimal]]]]) -> None:
    """Puts each arrival where the user confirmed. All or nothing."""
    for arrival, rows in items:
        item = await placements.resolve_item(session, arrival.ref)
        where = await _where(session, arrival, item.total)
        targets: dict[int, Decimal] = {}
        for location_id, qty in rows:
            if qty > 0:
                targets[location_id] = targets.get(location_id, ZERO) + qty
        if sum(targets.values(), ZERO) > where.pool:
            raise placements._bad(
                f"There are only {placements._fmt(where.pool)} of {item.name} to put away here."
            )
        if where.followed > 0:
            stays = min(where.followed, targets.get(where.usual, ZERO))
            leaving = where.followed - stays
            if leaving > 0:
                placement = where.kept[0]
                placement.qty = Decimal(placement.qty) - leaving
                session.add(
                    placements._event(
                        arrival.ref, PlacementEventKind.remove, leaving, from_id=where.usual, reason="Put away elsewhere"
                    )
                )
                await session.flush()
            targets[where.usual] = targets.get(where.usual, ZERO) - stays
        for location_id, qty in targets.items():
            if qty > 0:
                await placements.place(session, arrival.ref, location_id, qty, commit=False)
    await session.commit()


async def surplus(session: AsyncSession) -> list[Surplus]:
    """Stock in Awaiting Orders that no open order wants any more, e.g. after a cancellation."""
    awaiting = await placements.awaiting_ids(session)
    if not awaiting:
        return []
    out: list[Surplus] = []
    for row in (
        await session.scalars(
            select(StockPlacement).where(StockPlacement.location_id.in_(awaiting), StockPlacement.qty > 0)
        )
    ).all():
        ref = ItemRef(row.material_id, row.product_id, row.variant_id)
        item = await placements.resolve_item(session, ref)
        if ref.material_id is not None:
            wanted = sum(await _material_demand(session, ref.material_id), ZERO)
        else:
            owner = await _owner(session, ref.product_id, ref.variant_id)
            short = sum(
                _short(l)
                for l in await _open_lines(session)
                if (l.product_id, l.variant_id) == (ref.product_id, ref.variant_id)
            )
            wanted = Decimal(owner.allocated_qty + short)
        spare = Decimal(row.qty) - wanted
        if spare > 0:
            out.append(Surplus(*[ref.material_id, ref.product_id, ref.variant_id], item.name, item.unit, row.location_id, spare))
    return out
