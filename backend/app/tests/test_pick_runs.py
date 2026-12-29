"""Pick lists (docs/plan-pick-pack.md §4): what goes on one, and what a tick does to placements."""

from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.kitting import DefaultKittingMaterial, ProductKittingMaterial
from app.models.material import LegacyMaterialCategory, Material, MaterialAdjustmentMode, MaterialUnit
from app.models.order import Order, OrderLine, OrderStatus
from app.models.pick_run import PickLineState
from app.models.product import Product
from app.services import allocation, arrivals, pick_runs, placements
from app.services import locations as locs
from app.services.costing import create_adjustment
from app.services.placement_hooks import ItemRef


async def _setup(session, stock=20, shelf=8, loft=12):
    product = Product(name="Opener", sku="BO", current_stock=stock, allocated_qty=0)
    session.add(product)
    await session.commit()
    ref = ItemRef(product_id=product.id)
    ids = []
    for name, qty in (("Shelf", shelf), ("Loft", loft)):
        location = await locs.create_location(session, name, None)
        ids.append(location.id)
        if qty:
            await placements.place(session, ref, location.id, Decimal(qty))
    return product, ref, *ids


async def _order(session, product, qty):
    order = Order(status=OrderStatus.pending)
    order.lines = [OrderLine(ordered_qty=qty, product_id=product.id, needs_mapping=False)]
    session.add(order)
    await session.commit()
    await allocation.allocate_order(session, order, source="manual")
    await session.commit()
    return order


async def _where(session, ref):
    return {r.location_id: int(r.qty) for r in await placements.item_placements(session, ref)}


async def _lines(session, run_id, state=None):
    lines = (await pick_runs.read(session, run_id))["lines"]
    return [
        (l["location_id"], int(l["qty"]), l["state"].value) for l in lines if state is None or l["state"].value == state
    ]


async def _awaiting(session):
    return (await locs.awaiting_orders_location(session)).id


async def test_primary_first_then_the_rest(session):
    product, _, shelf, loft = await _setup(session)
    order = await _order(session, product, 10)
    run = await pick_runs.create(session, [order.id])
    assert await _lines(session, run.id) == [(loft, 2, "to_pick"), (shelf, 8, "to_pick")]


async def test_tick_moves_and_untick_moves_back(session):
    product, ref, shelf, loft = await _setup(session)
    order = await _order(session, product, 3)
    run = await pick_runs.create(session, None)
    line = (await pick_runs.read(session, run.id))["lines"][0]

    await pick_runs.pick(session, run.id, line["id"])
    await pick_runs.pick(session, run.id, line["id"])  # a second tap changes nothing
    awaiting = await _awaiting(session)
    assert await _where(session, ref) == {shelf: 5, loft: 12, awaiting: 3}
    assert product.current_stock == 20

    await pick_runs.unpick(session, run.id, line["id"])
    assert await _where(session, ref) == {shelf: 8, loft: 12}


async def test_an_emptied_primary_place_is_remembered(session):
    product, ref, shelf, loft = await _setup(session)
    await _order(session, product, 8)
    run = await pick_runs.create(session, None)
    await pick_runs.pick_all(session, run.id)
    primary = next(r for r in await placements.item_placements(session, ref) if r.is_primary)
    assert (primary.location_id, int(primary.qty)) == (shelf, 0)


async def test_shipping_takes_the_picked_stock(session):
    product, ref, shelf, loft = await _setup(session)
    order = await _order(session, product, 3)
    run = await pick_runs.create(session, None)
    await pick_runs.pick_all(session, run.id)
    await allocation.ship_order(session, order)
    await session.commit()
    assert await _where(session, ref) == {shelf: 5, loft: 12}


async def test_short_shelf_looks_elsewhere_and_undo_merges_it_back(session):
    product, ref, shelf, loft = await _setup(session)
    await _order(session, product, 8)
    run = await pick_runs.create(session, None)
    line = (await pick_runs.read(session, run.id))["lines"][0]

    await pick_runs.pick(session, run.id, line["id"], Decimal(5))
    assert sorted(await _lines(session, run.id)) == sorted([(shelf, 5, "picked"), (loft, 3, "to_pick")])

    await pick_runs.unpick(session, run.id, line["id"])
    assert await _lines(session, run.id) == [(shelf, 8, "to_pick")]


async def test_short_with_nowhere_else_is_not_found(session):
    product, _, shelf, loft = await _setup(session, stock=8, shelf=8, loft=0)
    order = await _order(session, product, 8)
    run = await pick_runs.create(session, None)
    line = (await pick_runs.read(session, run.id))["lines"][0]
    await pick_runs.pick(session, run.id, line["id"], Decimal(0))
    assert (None, 8, "not_found") in await _lines(session, run.id)
    # Still wanted: once the list is finished it can be picked again.
    await pick_runs.finish(session, run.id)
    assert (await pick_runs.readiness(session)).ready == [order.id]


async def test_stock_with_no_location(session):
    product, ref, shelf, loft = await _setup(session, stock=5, shelf=0, loft=0)
    await _order(session, product, 2)
    run = await pick_runs.create(session, None)
    assert await _lines(session, run.id) == [(None, 2, "to_pick")]
    line = (await pick_runs.read(session, run.id))["lines"][0]
    await pick_runs.pick(session, run.id, line["id"])
    assert await _where(session, ref) == {await _awaiting(session): 2}
    await pick_runs.unpick(session, run.id, line["id"])
    assert await _where(session, ref) == {}


async def test_what_was_picked_for_one_list_is_not_counted_for_the_next(session):
    product, _, shelf, loft = await _setup(session)
    first = await _order(session, product, 3)
    await pick_runs.pick_all(session, (await pick_runs.create(session, [first.id])).id)
    second = await _order(session, product, 2)
    run = await pick_runs.create(session, None)
    assert (await pick_runs.read(session, run.id))["order_ids"] == [second.id]
    assert await _lines(session, run.id) == [(shelf, 2, "to_pick")]


async def test_stock_already_set_aside_is_not_walked_to(session):
    product, ref, shelf, loft = await _setup(session)
    awaiting = await _awaiting(session)
    await placements.move_item(session, ref, shelf, awaiting, Decimal(2))
    await _order(session, product, 3)
    run = await pick_runs.create(session, None)
    assert sorted(await _lines(session, run.id), key=str) == sorted(
        [(None, 2, "already"), (shelf, 1, "to_pick")], key=str
    )


async def test_two_open_lists_do_not_send_you_for_the_same_units(session):
    product, _, shelf, loft = await _setup(session)
    first = await _order(session, product, 8)
    second = await _order(session, product, 2)
    await pick_runs.create(session, [first.id])
    run = await pick_runs.create(session, [second.id])
    assert await _lines(session, run.id) == [(loft, 2, "to_pick")]


async def test_a_cancelled_order_leaves_a_surplus_to_put_back(session):
    product, _, shelf, loft = await _setup(session)
    order = await _order(session, product, 3)
    await pick_runs.pick_all(session, (await pick_runs.create(session, None)).id)
    await allocation.deallocate_line(session, order.lines[0], 3)
    order.status = OrderStatus.cancelled
    await session.commit()
    assert [int(s.qty) for s in await arrivals.surplus(session)] == [3]


async def test_an_order_goes_on_one_open_list_at_a_time(session):
    product, *_ = await _setup(session)
    order = await _order(session, product, 2)
    run = await pick_runs.create(session, [order.id])
    assert (await pick_runs.readiness(session)).excluded == {order.id: f"On pick list #{run.id}."}
    with pytest.raises(HTTPException):
        await pick_runs.create(session, [order.id])
    await pick_runs.pick_all(session, run.id)
    await pick_runs.finish(session, run.id)
    assert (await pick_runs.readiness(session)).excluded == {order.id: "Already picked."}
    again = await pick_runs.create(session, [order.id])
    assert [s for _, _, s in await _lines(session, again.id)] == ["already"]


async def test_packaging_is_picked_too(session):
    product, *_ = await _setup(session)
    box = Material(name="Small box", category=LegacyMaterialCategory.other, unit=MaterialUnit.each)
    session.add(box)
    await session.commit()
    await create_adjustment(session, box.id, MaterialAdjustmentMode.adjust, Decimal(10), "opening")
    session.add(ProductKittingMaterial(product_id=product.id, material_id=box.id, qty_required=1))
    await session.commit()
    await _order(session, product, 1)
    run = await pick_runs.create(session, None)
    await pick_runs.pick_all(session, run.id)
    ref = ItemRef(material_id=box.id)
    assert await _where(session, ref) == {await _awaiting(session): 1}


async def test_default_packaging_is_left_off(session):
    product, *_ = await _setup(session)
    label = Material(name="Shipping label", category=LegacyMaterialCategory.other, unit=MaterialUnit.each)
    session.add(label)
    await session.commit()
    await create_adjustment(session, label.id, MaterialAdjustmentMode.adjust, Decimal(10), "opening")
    session.add(ProductKittingMaterial(product_id=product.id, material_id=label.id, qty_required=1))
    session.add(DefaultKittingMaterial(material_id=label.id, qty_required=1))
    await session.commit()
    await _order(session, product, 1)
    run = await pick_runs.create(session, None)
    assert [l["product_id"] for l in (await pick_runs.read(session, run.id))["lines"]] == [product.id]


async def test_part_allocated_orders_are_left_out(session):
    product, *_ = await _setup(session, stock=1, shelf=1, loft=0)
    order = await _order(session, product, 2)
    result = await pick_runs.readiness(session)
    assert result.ready == [] and result.excluded == {order.id: "Not fully allocated."}
    with pytest.raises(HTTPException):
        await pick_runs.create(session, [order.id])


async def test_a_finished_list_can_not_be_ticked(session):
    product, *_ = await _setup(session)
    await _order(session, product, 1)
    run = await pick_runs.create(session, None)
    await pick_runs.finish(session, run.id)
    line = (await pick_runs.read(session, run.id))["lines"][0]
    with pytest.raises(HTTPException) as err:
        await pick_runs.pick(session, run.id, line["id"])
    assert err.value.status_code == 409
