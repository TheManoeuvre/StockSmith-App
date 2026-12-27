"""Location limits and the moves they suggest (docs/plan-location-top-ups.md).

A limit says how much of an item a location can hold. With a source and a trigger level it also
produces a suggested move once the location runs down to that level. Nothing here moves stock:
confirming a suggestion is an ordinary ``placements.move_item``.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.location import StockLimit, StockPlacement, TopUpSkip
from app.models.material import Material
from app.models.notification import (
    NotificationAlertState,
    NotificationCategory,
    NotificationDeliveryMode,
    NotificationUrgency,
    parse_digest_hours,
)
from app.services import locations as locs
from app.services import placements
from app.services.notifications import (
    dispatch_notification,
    get_notification_settings,
    get_type_settings_map,
    resolve_alerts,
)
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
    # None, "today" (back tomorrow) or "until_change".
    muted: str | None = None
    source_low: bool = False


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
    await placements.forget_skip(session, ref, location_id)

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


async def suggestions(session: AsyncSession, today: date | None = None) -> list[TopUp]:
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
        # Running low: what's left couldn't fill this place again after it next runs down.
        source_low = held[source] < Decimal(limit.max_qty) - Decimal(limit.top_up_at)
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
                source_low=source_low,
            )
        )
    skips = {_skip_key(s): s for s in (await session.scalars(select(TopUpSkip))).all()}
    today = today or date.today()
    for t in out:
        skip = skips.get((t.to_location_id, t.material_id, t.product_id, t.variant_id))
        if skip is None:
            continue
        if skip.remind:
            t.muted = "today" if skip.skipped_on == today else None
        elif not (t.qty > Decimal(skip.qty) or (t.source_low and not skip.source_was_low)):
            t.muted = "until_change"
    return sorted(out, key=lambda t: (t.muted is not None, t.name.lower(), t.to_path))


def _skip_key(s: TopUpSkip) -> tuple:
    return (s.location_id, s.material_id, s.product_id, s.variant_id)


async def skip(session: AsyncSession, ref: ItemRef, location_id: int, remind: bool, today: date | None = None) -> None:
    today = today or date.today()
    due = next(
        (
            t
            for t in await suggestions(session, today)
            if (t.to_location_id, t.material_id, t.product_id, t.variant_id)
            == (location_id, ref.material_id, ref.product_id, ref.variant_id)
        ),
        None,
    )
    if due is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That top-up is no longer due.")
    await placements.forget_skip(session, ref, location_id)
    session.add(
        TopUpSkip(
            location_id=location_id,
            skipped_on=today,
            remind=remind,
            qty=due.qty,
            source_was_low=due.source_low,
            **ref.event_fields(),
        )
    )
    await session.commit()


async def unskip(session: AsyncSession, ref: ItemRef, location_id: int) -> None:
    await placements.forget_skip(session, ref, location_id)
    await session.commit()


# --- The daily reminder ---------------------------------------------------------------------

_STATE_KEY = "top_ups_reminder"


async def check_reminder(session: AsyncSession, now: datetime | None = None) -> None:
    """Raises at most one "N items need topping up" notification a day, from the first digest
    time onwards so that it goes out in that digest. Says nothing when nothing is due."""
    config = (await get_type_settings_map(session)).get(NotificationCategory.top_ups_due)
    if config is None or not config.enabled:
        return
    now = now or datetime.now()
    hours = parse_digest_hours((await get_notification_settings(session)).digest_hours_local)
    if now.hour < (hours[0] if hours else 9):
        return
    state = await session.scalar(
        select(NotificationAlertState).where(
            NotificationAlertState.alert_key == _STATE_KEY, NotificationAlertState.entity_key == "global"
        )
    )
    today = now.date()
    if state is not None and state.last_status == today.isoformat():
        return

    count = sum(1 for t in await suggestions(session, today) if t.muted is None)
    await resolve_alerts(session, category=NotificationCategory.top_ups_due)  # yesterday's is stale
    if count:
        if state is None:
            state = NotificationAlertState(alert_key=_STATE_KEY, entity_key="global", last_status="")
            session.add(state)
        state.last_status = today.isoformat()
        await dispatch_notification(
            session,
            category=NotificationCategory.top_ups_due,
            urgency=NotificationUrgency.digest,
            title=f"{count} item{'s need' if count != 1 else ' needs'} topping up",
            body="Open Top-ups to see what to move.",
            delivery_mode=config.delivery_mode or NotificationDeliveryMode.digest,
            related_entity_type="top_ups",
        )
    await session.commit()

