"""Location limits and suggested top-ups (docs/plan-location-top-ups.md)."""

from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models.material import MaterialAdjustmentMode
from app.models.notification import Notification, NotificationCategory
from app.services import locations as locs
from app.services import placements, top_ups
from app.services.costing import create_adjustment
from app.tests.test_locations import _material, _qty


async def _setup(session, *, workspace=0, overflow=0, can_split=True, pack=None, unit_qty=None):
    """A material split between a workspace box and an overflow shelf."""
    ref = await _material(session, qty=unit_qty or workspace + overflow)
    material = await session.get(top_ups.Material, 1)
    material.can_split, material.pack_size = can_split, pack
    box = await locs.create_location(session, "Box", None)
    shelf = await locs.create_location(session, "Overflow", None)
    if overflow:
        await placements.place(session, ref, shelf.id, Decimal(overflow))
    if workspace:
        await placements.place(session, ref, box.id, Decimal(workspace))
    return ref, box.id, shelf.id


async def _limit(session, ref, box, shelf, max_qty, at):
    return await top_ups.set_limit(session, ref, box, Decimal(max_qty), Decimal(at), shelf)


async def test_tops_up_to_the_maximum_once_it_runs_down(session):
    ref, box, shelf = await _setup(session, workspace=5, overflow=36)
    await _limit(session, ref, box, shelf, 20, 5)

    [move] = await top_ups.suggestions(session)

    assert (move.from_location_id, move.to_location_id, move.qty) == (shelf, box, Decimal(15))


async def test_nothing_to_do_above_the_level(session):
    ref, box, shelf = await _setup(session, workspace=6, overflow=36)
    await _limit(session, ref, box, shelf, 20, 5)

    assert await top_ups.suggestions(session) == []


async def test_whole_packs_only_when_it_cannot_be_split(session):
    ref, box, shelf = await _setup(session, workspace=800, overflow=5000, can_split=False, pack=1000)
    await _limit(session, ref, box, shelf, 3000, 1000)

    [move] = await top_ups.suggestions(session)

    assert move.qty == Decimal(2000)


async def test_places_sharing_a_source_are_not_offered_the_same_stock(session):
    ref, box, shelf = await _setup(session, workspace=2, overflow=10)
    printer = await locs.create_location(session, "Printer", None)
    await _limit(session, ref, box, shelf, 20, 5)
    await _limit(session, ref, printer.id, shelf, 8, 1)

    moves = await top_ups.suggestions(session)

    assert sum(m.qty for m in moves) == Decimal(10)


async def test_moving_past_the_maximum_is_refused(session):
    ref, box, shelf = await _setup(session, workspace=5, overflow=36)
    await _limit(session, ref, box, shelf, 20, 5)

    with pytest.raises(HTTPException, match="holds at most 20"):
        await placements.move_item(session, ref, shelf, box, Decimal(16))


async def test_a_maximum_below_what_is_there_is_refused(session):
    ref, box, shelf = await _setup(session, workspace=5, overflow=36)

    with pytest.raises(HTTPException, match="already 5 there"):
        await top_ups.set_limit(session, ref, box, Decimal(4), None, None)


async def test_the_topped_up_place_is_used_first(session):
    ref, box, shelf = await _setup(session, overflow=30, unit_qty=30)
    await _limit(session, ref, box, shelf, 20, 5)
    [move] = await top_ups.suggestions(session)
    await placements.move_item(session, ref, shelf, box, move.qty)

    await create_adjustment(session, 1, MaterialAdjustmentMode.adjust, Decimal(-3), "used")

    assert await _qty(session, ref) == {box: Decimal(17), shelf: Decimal(10)}


async def test_stock_arriving_stops_at_the_maximum(session):
    ref = await _material(session, qty=4)
    box = await locs.create_location(session, "Box", None)
    await placements.place(session, ref, box.id, Decimal(4))
    await top_ups.set_limit(session, ref, box.id, Decimal(5), None, None)

    await create_adjustment(session, 1, MaterialAdjustmentMode.adjust, Decimal(2), "delivery")

    assert await _qty(session, ref) == {box.id: Decimal(5)}
    assert (await placements.stored_in(session, ref)).unassigned == Decimal(1)


async def test_archiving_the_source_keeps_the_maximum_but_stops_top_ups(session):
    ref, box, shelf = await _setup(session, workspace=5)
    await _limit(session, ref, box, shelf, 20, 5)

    await locs.set_archived(session, shelf, True)

    [limit] = await top_ups.item_limits(session, ref)
    assert (limit.max_qty, limit.source_location_id, limit.top_up_at) == (Decimal(20), None, None)


async def _due(session, *, overflow=36):
    ref, box, shelf = await _setup(session, workspace=5, overflow=overflow)
    await _limit(session, ref, box, shelf, 20, 5)
    return ref, box, shelf


async def _muted(session, day):
    [move] = await top_ups.suggestions(session, day)
    return move.muted


async def test_a_skip_with_reminder_lasts_the_day(session):
    ref, box, _ = await _due(session)

    await top_ups.skip(session, ref, box, True, today=date(2026, 1, 1))

    assert await _muted(session, date(2026, 1, 1)) == "today"
    assert await _muted(session, date(2026, 1, 2)) is None


async def test_a_muted_skip_returns_when_the_move_grows(session):
    ref, box, _ = await _due(session)
    await top_ups.skip(session, ref, box, False, today=date(2026, 1, 1))
    assert await _muted(session, date(2026, 2, 1)) == "until_change"

    await create_adjustment(session, 1, MaterialAdjustmentMode.adjust, Decimal(-2), "used")

    assert await _muted(session, date(2026, 2, 1)) is None


async def test_putting_stock_in_forgets_the_skip(session):
    ref, box, shelf = await _due(session)
    await top_ups.skip(session, ref, box, False)

    await placements.move_item(session, ref, shelf, box, Decimal(1))
    await create_adjustment(session, 1, MaterialAdjustmentMode.adjust, Decimal(-1), "used")

    assert await _muted(session, date.today()) is None


async def test_one_reminder_a_day_counting_only_what_is_not_skipped(session):
    ref, box, _ = await _due(session)

    async def raised():
        rows = await session.scalars(
            select(Notification).where(Notification.category == NotificationCategory.top_ups_due)
        )
        return [n.title for n in rows]

    await top_ups.check_reminder(session, datetime(2026, 1, 1, 7))  # before the first digest
    assert await raised() == []
    await top_ups.check_reminder(session, datetime(2026, 1, 1, 9))
    await top_ups.check_reminder(session, datetime(2026, 1, 1, 17))
    assert await raised() == ["1 item needs topping up"]

    await top_ups.skip(session, ref, box, False)
    await top_ups.check_reminder(session, datetime(2026, 1, 2, 9))
    assert await raised() == ["1 item needs topping up"]
