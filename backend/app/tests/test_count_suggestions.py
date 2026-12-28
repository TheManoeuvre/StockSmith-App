"""The suggested small stock take: what it picks, how it groups, and what it leaves out."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.models.material import LegacyMaterialCategory, Material, MaterialAdjustmentMode, MaterialUnit
from app.models.product import Product
from app.models.stock_take import StockTake
from app.routers.stock_takes import list_stock_takes, stock_take_item_info
from app.schemas.stock_take import BulkLineCount, ScopeItemRef, StockTakeScope
from app.services import count_suggestions, locations as locs, placements, stock_takes
from app.services.costing import create_adjustment
from app.services.placement_hooks import ItemRef


async def _material(session, mid, name, qty=5):
    session.add(Material(id=mid, name=name, category=LegacyMaterialCategory.other, unit=MaterialUnit.g))
    await session.commit()
    await create_adjustment(session, mid, MaterialAdjustmentMode.adjust, Decimal(qty), "opening")
    return ItemRef(material_id=mid)


async def _counted(session, mid, days_ago):
    material = await session.get(Material, mid)
    material.last_stock_take_at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    await session.commit()


def _picked(suggestion):
    return StockTakeScope(
        include_materials=True,
        include_products=True,
        location_id=suggestion.location_id,
        selected_items=[
            ScopeItemRef(material_id=i.material_id, product_id=i.product_id, variant_id=i.variant_id)
            for i in suggestion.items
        ],
    )


async def test_suggests_the_shelf_with_the_most_due_and_can_start_it(session):
    workshop = await locs.create_location(session, "Workshop", None)
    rack = await locs.create_location(session, "Oils rack", workshop.id)
    bin_ = await locs.create_location(session, "Bin 1", rack.id)
    for mid, name in ((1, "Lavender"), (2, "Eucalyptus")):
        ref = await _material(session, mid, name)
        await placements.place(session, ref, bin_.id, Decimal(5))
    await _material(session, 3, "Loose wax")

    first = await count_suggestions.suggest(session, size=10, skip=0)
    assert (first.kind, first.title, first.location_id) == ("due", "Workshop › Oils rack", rack.id)
    assert [i.name for i in first.items] == ["Eucalyptus", "Lavender"]
    assert all(i.never_counted for i in first.items)
    assert first.alternatives == 1

    other = await count_suggestions.suggest(session, size=10, skip=1)
    assert [i.name for i in other.items] == ["Loose wax"]
    assert other.location_id is None

    take, _ = await stock_takes.create_stock_take(session, _picked(first))
    assert take.location_id == rack.id


async def test_size_limits_the_take_and_open_takes_are_left_out(session):
    for mid in range(1, 5):
        await _material(session, mid, f"Wax {mid}")

    first = await count_suggestions.suggest(session, size=2, skip=0)
    assert [i.name for i in first.items] == ["Wax 1", "Wax 2"]
    await stock_takes.create_stock_take(session, _picked(first))

    second = await count_suggestions.suggest(session, size=10, skip=0)
    assert [i.name for i in second.items] == ["Wax 3", "Wax 4"]
    assert (second.stats.due, second.stats.still_due, second.stats.waiting_takes) == (4, 2, 0)


async def test_a_fully_counted_take_is_waiting_and_shows_its_differences(session):
    await _material(session, 1, "Wax")
    await _material(session, 2, "Wick")
    first = await count_suggestions.suggest(session, size=1, skip=0)
    take, _ = await stock_takes.create_stock_take(session, _picked(first))
    info = await stock_take_item_info(take.id, session)
    await stock_takes.set_line_counts(session, take.id, [BulkLineCount(line_id=info[0].line_id, counted_qty=Decimal(4))])

    stats = (await count_suggestions.suggest(session, size=10, skip=0)).stats
    assert (stats.waiting_takes, stats.awaiting_approval, stats.still_due) == (1, 1, 1)
    [listed] = await list_stock_takes(session)
    assert listed.difference_count == 1


async def test_with_nothing_due_it_offers_busy_stock_then_whatever_is_next(session):
    await _material(session, 1, "Wax")
    await _counted(session, 1, days_ago=10)
    session.add(Product(id=1, name="Candle", sku="C", current_stock=3, allocated_qty=2))
    await session.commit()
    product = await session.get(Product, 1)
    product.last_stock_take_at = datetime.now(timezone.utc) - timedelta(days=8)
    await session.commit()

    busy = await count_suggestions.suggest(session, size=10, skip=0)
    assert busy.kind == "busy"
    assert [(i.name, i.on_orders) for i in busy.items] == [("Candle", 2)]

    product.last_stock_take_at = datetime.now(timezone.utc)
    await session.commit()
    assert (await count_suggestions.suggest(session, size=10, skip=0)).kind == "upcoming"

    product.allocated_qty = 0
    await session.commit()
    upcoming = await count_suggestions.suggest(session, size=10, skip=0)
    assert upcoming.kind == "upcoming"
    assert [i.name for i in upcoming.items] == ["Wax", "Candle"]
    assert upcoming.items[0].next_due_at is not None


async def test_nothing_at_all(session):
    assert (await count_suggestions.suggest(session, size=10, skip=0)).kind == "none"
    assert (await session.scalars(select(StockTake))).all() == []
