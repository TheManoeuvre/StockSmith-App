"""A small stock take worth doing next, for starting one from a phone or tablet.

Due items come first, grouped so they can be counted standing in one place: by shelf where an item
is kept entirely in one location, otherwise by category. With nothing due, what open orders and
recent use lean on most (skipping anything counted this week); failing that, whatever falls due next. Items already on an open stock take
are never suggested, so counting can carry on while earlier takes wait to be approved.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.location import StockPlacement
from app.models.material import Material
from app.models.product import Product
from app.models.stock_take import StockTake, StockTakeLine, StockTakeStatus
from app.models.variant import ProductVariant
from app.schemas.count_suggestion import CountStats, CountSuggestion, SuggestedItem
from app.schemas.stock_take import ScopeItemRead, StockTakeScope
from app.services import abc, forecasting, placements, stock_takes
from app.services import locations as locs
from app.services.platforms.base import ensure_utc

Key = tuple[int | None, int | None, int | None]


def _key(item) -> Key:
    return (item.material_id, item.product_id, item.variant_id)


@dataclass
class _Group:
    title: str
    location_id: int | None
    items: list[ScopeItemRead]


async def _open_takes(session: AsyncSession) -> tuple[set[Key], int, int]:
    """Items on open takes, and how many takes (and lines) are fully counted and waiting."""
    rows = (
        await session.execute(
            select(StockTakeLine)
            .join(StockTake, StockTake.id == StockTakeLine.stock_take_id)
            .where(StockTake.status == StockTakeStatus.open)
        )
    ).scalars()
    by_take: dict[int, list[StockTakeLine]] = {}
    for line in rows:
        by_take.setdefault(line.stock_take_id, []).append(line)
    waiting = [lines for lines in by_take.values() if all(line.counted_qty is not None for line in lines)]
    busy = {_key(line) for lines in by_take.values() for line in lines}
    return busy, len(waiting), sum(len(lines) for lines in waiting)


async def _shelves(session: AsyncSession) -> tuple[dict, dict[Key, int]]:
    """For items kept wholly in one place, the shelf (second level of the tree) to count them at."""
    nodes = await locs.load_nodes(session)
    rows: dict[Key, list[StockPlacement]] = {}
    for row in (await session.scalars(select(StockPlacement))).all():
        rows.setdefault(_key(row), []).append(row)
    out: dict[Key, int] = {}
    for item in await placements.placeable_items(session):
        key = _key(item.ref)
        here = rows.get(key, [])
        # Only then does counting the place count the item: see stock_take_locations.
        if len(here) == 1 and Decimal(here[0].qty or 0) == item.total:
            out[key] = locs.path_ids(nodes, here[0].location_id)[:2][-1]
    return nodes, out


def _category_title(item: ScopeItemRead) -> str:
    if item.group:
        return item.group
    return "Finished products" if item.section == "Products" else "Materials"


async def suggest(session: AsyncSession, size: int, skip: int, now: datetime | None = None) -> CountSuggestion:
    now = now or datetime.now(timezone.utc)
    everything = await stock_takes.list_scope_items(
        session, StockTakeScope(include_materials=True, include_products=True)
    )
    due = {_key(d): d for d in await abc.compute_due_for_count(session, now)}
    taken, waiting_takes, waiting_lines = await _open_takes(session)
    free = [item for item in everything if _key(item) not in taken]
    week_ago = now - timedelta(days=7)
    stats = CountStats(
        due=len(due),
        never_counted=sum(1 for d in due.values() if d.last_stock_take_at is None),
        counted_this_week=sum(
            1 for i in everything if i.last_stock_take_at and ensure_utc(i.last_stock_take_at) >= week_ago
        ),
        waiting_takes=waiting_takes,
        awaiting_approval=waiting_lines,
        still_due=sum(1 for item in free if _key(item) in due),
    )

    def suggested(item: ScopeItemRead, **extra) -> SuggestedItem:
        d = due.get(_key(item))
        return SuggestedItem(
            material_id=item.material_id,
            product_id=item.product_id,
            variant_id=item.variant_id,
            name=item.name,
            never_counted=item.last_stock_take_at is None,
            days_overdue=d.days_overdue if d else None,
            **extra,
        )

    due_free = [item for item in free if _key(item) in due]
    if due_free:
        nodes, shelves = await _shelves(session)
        groups: dict[tuple, _Group] = {}
        for item in due_free:
            shelf = shelves.get(_key(item))
            key = ("place", shelf) if shelf is not None else ("category", item.section, item.group)
            if key not in groups:
                title = locs.display_path(nodes, shelf) if shelf is not None else _category_title(item)
                groups[key] = _Group(title, shelf, [])
            groups[key].items.append(item)
        ranked = sorted(groups.values(), key=lambda g: (-len(g.items), g.title.lower()))
        group = ranked[skip % len(ranked)]
        # Never counted first, then longest overdue: the order compute_due_for_count uses.
        order = {key: n for n, key in enumerate(due)}
        chosen = sorted(group.items, key=lambda i: order[_key(i)])[:size]
        return CountSuggestion(
            kind="due",
            title=group.title,
            location_id=group.location_id,
            items=[suggested(i) for i in chosen],
            alternatives=len(ranked) - 1,
            stats=stats,
        )

    # Something just counted isn't worth another look, however busy.
    stale = [i for i in free if i.last_stock_take_at is None or ensure_utc(i.last_stock_take_at) < week_ago]
    busy = await _busy(session, stale)
    if busy:
        return _page("busy", [suggested(item, **extra) for item, extra in busy], size, skip, stats)

    upcoming = await _upcoming(session, free)
    if upcoming:
        return _page(
            "upcoming", [suggested(item, next_due_at=when) for when, item in upcoming], size, skip, stats
        )
    return CountSuggestion(kind="none", items=[], alternatives=0, stats=stats)


def _page(kind: str, items: list[SuggestedItem], size: int, skip: int, stats: CountStats) -> CountSuggestion:
    pages = math.ceil(len(items) / size)
    start = (skip % pages) * size
    return CountSuggestion(kind=kind, items=items[start : start + size], alternatives=pages - 1, stats=stats)


async def _busy(session: AsyncSession, free: list[ScopeItemRead]) -> list[tuple[ScopeItemRead, dict]]:
    """Finished stock promised to open orders, then materials running out soonest."""
    by_key = {_key(i): i for i in free}
    ordered: list[tuple[ScopeItemRead, dict]] = []
    promised: list[tuple[int, Key]] = []
    for product in (await session.scalars(select(Product).where(Product.allocated_qty > 0))).all():
        promised.append((product.allocated_qty, (None, product.id, None)))
    for variant in (await session.scalars(select(ProductVariant).where(ProductVariant.allocated_qty > 0))).all():
        promised.append((variant.allocated_qty, (None, variant.product_id, variant.id)))
    for qty, key in sorted(promised, key=lambda p: -p[0]):
        if key in by_key:
            ordered.append((by_key[key], {"on_orders": qty}))

    forecasts = await forecasting.compute_material_forecasts(session, include_all=True)
    for f in sorted((f for f in forecasts if f.weeks_of_supply is not None), key=lambda f: f.weeks_of_supply):
        key = (f.material_id, None, None)
        if key in by_key:
            ordered.append((by_key[key], {"weeks_of_supply": f.weeks_of_supply}))
    return ordered


async def _upcoming(session: AsyncSession, free: list[ScopeItemRead]) -> list[tuple[datetime, ScopeItemRead]]:
    rules = await abc.load_rules(session)
    materials = {m.id: m for m in (await session.scalars(select(Material))).all()}
    products = {p.id: p for p in (await session.scalars(select(Product))).all()}
    out = []
    for item in free:
        if item.last_stock_take_at is None:
            continue
        resolved = (
            rules.for_material(materials[item.material_id])
            if item.material_id is not None
            else rules.for_product(products[item.product_id])
        )
        out.append((ensure_utc(item.last_stock_take_at) + timedelta(days=resolved.interval_days), item))
    return sorted(out, key=lambda pair: (pair[0], pair[1].name.lower()))
