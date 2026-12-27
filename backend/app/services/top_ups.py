"""Location limits and the moves they suggest (docs/plan-location-top-ups.md).

A limit says how much of an item a location can hold. With a source and a trigger level it also
produces a suggested move once the location runs down to that level. Nothing here moves stock:
confirming a suggestion is an ordinary ``placements.move_item``.
"""

from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.location import StockLimit, StockPlacement
from app.models.material import Material
from app.services import locations as locs
from app.services import placements
from app.services.placement_hooks import ItemRef

ZERO = Decimal(0)


@dataclass
class LimitView:
    id: int
    location_id: int
    location_path: list[str]
    max_qty: Decimal
    top_up_at: Decimal | None
    source_location_id: int | None
    source_path: list[str] | None
    warning: str | None = None


@dataclass
class TopUp:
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


async def _whole_pack(session: AsyncSession, material_id: int | None) -> Decimal | None:
    """The amount a move has to be a multiple of, or None if any amount will do."""
    if material_id is None:
        return None
    material = await session.get(Material, material_id)
    if material is None or material.can_split or not material.pack_size:
        return None
    return Decimal(material.pack_size)


async def _view(session: AsyncSession, row: StockLimit, nodes: dict) -> LimitView:
    pack = await _whole_pack(session, row.material_id)
    warning = None
    if pack and row.top_up_at is not None and Decimal(row.max_qty) - Decimal(row.top_up_at) < pack:
        warning = "A whole pack may not fit when this runs low. Raise the maximum or lower the top-up level."
    return LimitView(
        row.id,
        row.location_id,
        locs.path_names(nodes, row.location_id),
        Decimal(row.max_qty),
        None if row.top_up_at is None else Decimal(row.top_up_at),
        row.source_location_id,
        locs.path_names(nodes, row.source_location_id) if row.source_location_id else None,
        warning,
    )


async def item_limits(session: AsyncSession, ref: ItemRef) -> list[LimitView]:
    await placements.resolve_item(session, ref)
    nodes = await locs.load_nodes(session)
    rows = (
        await session.scalars(select(StockLimit).where(*ref.owner_filters(StockLimit)).order_by(StockLimit.id))
    ).all()
    return [await _view(session, r, nodes) for r in rows]


async def set_limit(
    session: AsyncSession,
    ref: ItemRef,
    location_id: int,
    max_qty: Decimal,
    top_up_at: Decimal | None,
    source_location_id: int | None,
) -> LimitView:
    """Creates or replaces the item's limit for one location."""
    item = await placements.resolve_item(session, ref)
    await placements._validate_qty(session, item, max_qty)
    locs.refuse_if_awaiting(await placements._live_location(session, location_id), "set a limit on")
    if (top_up_at is None) != (source_location_id is None):
        raise placements._bad("To suggest top-ups, give both a level to top up at and a place to take from.")
    if source_location_id is not None:
        if source_location_id == location_id:
            raise placements._bad("A location can’t be topped up from itself.")
        locs.refuse_if_awaiting(await placements._live_location(session, source_location_id), "top up from")
        if top_up_at < 0 or top_up_at >= max_qty:
            raise placements._bad("The top-up level must be below the maximum, and not negative.")
        if top_up_at > 0:
            await placements._validate_qty(session, item, top_up_at)

    rows = await placements.item_placements(session, ref)
    here = next((r for r in rows if r.location_id == location_id), None)
    if here is not None and Decimal(here.qty or 0) > max_qty:
        raise placements._bad(
            f"There are already {placements._fmt(Decimal(here.qty))} there. Move some out, or set a higher maximum."
        )

    limit = await placements.limit_for(session, ref, location_id)
    if limit is None:
        limit = StockLimit(location_id=location_id, **ref.event_fields())
        session.add(limit)
    limit.max_qty = max_qty
    limit.top_up_at = top_up_at
    limit.source_location_id = source_location_id

    if source_location_id is not None:
        await _use_first(session, ref, rows, here, location_id, source_location_id)

    await session.commit()
    await session.refresh(limit)
    return await _view(session, limit, await locs.load_nodes(session))


async def _use_first(
    session: AsyncSession,
    ref: ItemRef,
    rows: list[StockPlacement],
    here: StockPlacement | None,
    location_id: int,
    source_location_id: int,
) -> None:
    """A place that is topped up is the one stock is used from, so it takes over as primary from
    its source. An empty row is kept for it, so arriving stock isn't all sent to the source."""
    primary = next((r for r in rows if r.is_primary), None)
    takes_over = primary is None or primary.location_id == source_location_id
    if takes_over and primary is not None:
        primary.is_primary = False
        await session.flush()  # one primary per item
    if here is None:
        session.add(StockPlacement(location_id=location_id, qty=0, is_primary=takes_over, **ref.event_fields()))
    elif takes_over:
        here.is_primary = True


async def delete_limit(session: AsyncSession, limit_id: int) -> None:
    limit = await session.get(StockLimit, limit_id)
    if limit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Limit not found")
    await session.delete(limit)
    await session.commit()


async def suggestions(session: AsyncSession) -> list[TopUp]:
    """Every location that has run down to its top-up level and can be helped by its source.

    The amount fills it to the maximum, capped by what the source holds, and rounded down to
    whole packs for materials that can't be split. Where several places share a source, the
    source's stock is only offered once, to the emptiest (relative to its maximum) first.
    """
    limits = (await session.scalars(select(StockLimit).where(StockLimit.source_location_id.is_not(None)))).all()
    if not limits:
        return []
    items = {(i.ref.material_id, i.ref.product_id, i.ref.variant_id): i for i in await placements.placeable_items(session)}
    held = {
        (p.location_id, p.material_id, p.product_id, p.variant_id): Decimal(p.qty or 0)
        for p in (await session.scalars(select(StockPlacement))).all()
    }
    nodes = await locs.load_nodes(session)

    due = []
    for limit in limits:
        key = (limit.material_id, limit.product_id, limit.variant_id)
        here = held.get((limit.location_id, *key), ZERO)
        if key in items and here <= Decimal(limit.top_up_at):
            due.append((here / Decimal(limit.max_qty), limit.id, limit, key, here))

    out: list[TopUp] = []
    for _, _, limit, key, here in sorted(due, key=lambda d: (d[0], d[1])):
        source = (limit.source_location_id, *key)
        qty = min(Decimal(limit.max_qty) - here, held.get(source, ZERO))
        pack = await _whole_pack(session, limit.material_id)
        if pack:
            qty = (qty // pack) * pack
        if qty <= 0:
            continue
        held[source] -= qty
        item = items[key]
        out.append(
            TopUp(
                *key,
                item.name,
                item.unit,
                limit.source_location_id,
                locs.path_names(nodes, limit.source_location_id),
                limit.location_id,
                locs.path_names(nodes, limit.location_id),
                here,
                Decimal(limit.max_qty),
                qty,
            )
        )
    return sorted(out, key=lambda t: (t.name.lower(), t.to_path))
