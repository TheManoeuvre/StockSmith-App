"""Splitting arriving stock: Awaiting Orders, then the usual place, then overflow."""

from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.material import MaterialAdjustmentMode
from app.models.order import Order, OrderLine
from app.models.product import Product
from app.services import arrivals, locations as locs, locations_csv, placements, top_ups
from app.services.costing import create_adjustment
from app.tests.test_locations import _material, _product, _qty


async def _order(session, product_id, qty, allocated=0):
    order = Order(buyer_name="Sam")
    session.add(order)
    await session.flush()
    session.add(OrderLine(order_id=order.id, product_id=product_id, ordered_qty=qty, allocated_qty=allocated))
    await session.commit()


async def _build(session, ref, qty):
    """Stock going up the way a build or manual increase does it."""
    product = await session.get(Product, ref.product_id)
    product.current_stock += qty
    await session.commit()


async def _plan(session, ref, qty, **kw):
    [split] = await arrivals.preview(session, [arrivals.Arrival(ref, Decimal(qty), **kw)])
    return split


async def _confirm(session, ref, split, **kw):
    arrival = arrivals.Arrival(ref, split.qty, **kw)
    await arrivals.apply(session, [(arrival, [(r.location_id, r.qty) for r in split.rows])])


async def test_orders_first_then_the_box_then_overflow(session):
    ref = await _product(session, stock=4)
    box = await locs.create_location(session, "Box", None)
    shelf = await locs.create_location(session, "Overflow", None)
    await placements.place(session, ref, box.id, Decimal(4))
    await top_ups.set_limit(session, ref, box.id, Decimal(5), Decimal(0), shelf.id)
    await _order(session, 1, 6, allocated=4)  # two short
    await _build(session, ref, 5)

    split = await _plan(session, ref, 5)

    assert [(r.kind, r.qty) for r in split.rows] == [("awaiting", 2), ("usual", 1), ("overflow", 2)]
    await _confirm(session, ref, split)
    awaiting = split.rows[0].location_id
    assert await _qty(session, ref) == {box.id: Decimal(5), awaiting: Decimal(2), shelf.id: Decimal(2)}


async def test_stock_that_already_followed_can_be_moved_out_for_an_order(session):
    ref = await _product(session, stock=1)
    box = await locs.create_location(session, "Box", None)
    await placements.place(session, ref, box.id, Decimal(1))
    await _order(session, 1, 2)
    await _build(session, ref, 3)  # follows into the box
    assert await _qty(session, ref) == {box.id: Decimal(4)}

    split = await _plan(session, ref, 3)
    await _confirm(session, ref, split)

    awaiting = split.rows[0].location_id
    assert await _qty(session, ref) == {box.id: Decimal(2), awaiting: Decimal(2)}


async def test_nothing_to_ask_when_it_has_already_gone_to_the_right_place(session):
    ref = await _product(session, stock=1)
    box = await locs.create_location(session, "Box", None)
    await placements.place(session, ref, box.id, Decimal(1))
    await _build(session, ref, 3)

    assert (await _plan(session, ref, 3)).ask is False


async def test_awaiting_orders_is_used_first_and_disappears_when_empty(session):
    ref = await _product(session, stock=0)
    box = await locs.create_location(session, "Box", None)
    await _order(session, 1, 2)
    await _build(session, ref, 5)
    split = await _plan(session, ref, 5)
    await arrivals.apply(
        session, [(arrivals.Arrival(ref, Decimal(5)), [(split.rows[0].location_id, Decimal(2)), (box.id, Decimal(3))])]
    )

    product = await session.get(Product, 1)
    product.current_stock -= 2
    await session.commit()

    assert await _qty(session, ref) == {box.id: Decimal(3)}


async def test_a_delivery_only_sets_aside_what_stock_on_hand_cannot_cover(session):
    from app.models.product import ProductMaterial

    wax = await _material(session, qty=3)
    await _product(session, stock=0)
    session.add(ProductMaterial(product_id=1, material_id=1, qty_required=2))
    await locs.create_location(session, "Shelf", None)
    await _order(session, 1, 4)  # needs 8, has 3
    await create_adjustment(session, 1, MaterialAdjustmentMode.adjust, Decimal(10), "delivery")

    split = await _plan(session, wax, 10)

    assert [(r.kind, r.qty) for r in split.rows if r.kind == "awaiting"] == [("awaiting", 5)]


async def test_what_no_order_wants_any_more_is_surplus(session):
    ref = await _product(session, stock=0)
    await locs.create_location(session, "Box", None)
    await _order(session, 1, 2)
    await _build(session, ref, 2)
    await _confirm(session, ref, await _plan(session, ref, 2))
    assert await arrivals.surplus(session) == []

    for line in (await session.scalars(__import__("sqlalchemy").select(OrderLine))).all():
        (await session.get(Order, line.order_id)).status = "cancelled"
    await session.commit()

    [spare] = await arrivals.surplus(session)
    assert spare.qty == Decimal(2)


async def test_awaiting_orders_can_be_moved_but_not_deleted(session):
    office = await locs.create_location(session, "Office", None)
    awaiting = await locs.awaiting_orders_location(session)
    await session.commit()

    await locs.move_location(session, awaiting.id, office.id)
    # Still the same built-in place afterwards, not a second one made at the top level.
    again = await locs.awaiting_orders_location(session)
    assert (again.id, again.parent_id) == (awaiting.id, office.id)

    with pytest.raises(HTTPException, match="built in"):
        await locs.delete_location(session, awaiting.id)
    result = await locations_csv.import_locations_csv(session, b"path,archived\nOffice > Awaiting Orders,yes\n")
    assert "built in" in result["failed"][0]["error"]

    await locs.move_location(session, awaiting.id, None)
    assert (await locs.get_location(session, awaiting.id)).parent_id is None


async def test_awaiting_orders_cannot_be_archived_or_limited(session):
    ref = await _product(session, stock=0)
    awaiting = await locs.awaiting_orders_location(session)
    await session.commit()

    with pytest.raises(HTTPException, match="built in"):
        await locs.set_archived(session, awaiting.id, True)
    with pytest.raises(HTTPException, match="built in"):
        await top_ups.set_limit(session, ref, awaiting.id, Decimal(5), None, None)
