"""Orders waiting to be made must lower what's offered for sale (services/demand.py).

The reported case: materials for 10, 8 orders waiting, listing still advertised 10.
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest_asyncio

from app.models.kitting import OrderKittingOverride, ProductKittingMaterial
from app.models.material import Material
from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Personalisation, Product, ProductMaterial
from app.models.variant import ProductVariant
from app.routers import products
from app.services import allocation, kitting, listing_push


async def _material(session, id, qty):
    session.add(Material(id=id, name=f"M{id}", category="other", unit="each", current_qty=Decimal(qty)))
    await session.flush()


async def _product(session, id, material_id, stock=0, box_id=None):
    session.add(Product(id=id, name=f"P{id}", sku=f"SKU-{id}", current_stock=stock))
    await session.flush()
    session.add(ProductMaterial(product_id=id, material_id=material_id, qty_required=Decimal(1)))
    if box_id:
        session.add(ProductKittingMaterial(product_id=id, material_id=box_id, qty_required=Decimal(1)))
    await session.flush()


async def _order(session, product_id, qty, **fields):
    order = Order(status=OrderStatus.pending, order_placed_at=datetime.now(timezone.utc), **fields)
    session.add(order)
    await session.flush()
    session.add(OrderLine(order_id=order.id, product_id=product_id, ordered_qty=qty))
    await session.flush()
    await allocation.allocate_order(session, order)
    return order


@pytest_asyncio.fixture
async def shared(session, pushes):
    """Two products drawing on one material with enough for 10."""
    await _material(session, 1, 10)
    await _product(session, 1, 1)
    await _product(session, 2, 1)
    return pushes


async def _qty(session, product_id):
    return await listing_push.resolve_push_quantity(session, product_id, None)


async def test_waiting_orders_come_out_of_what_can_be_sold(session, shared):
    await _order(session, 1, 8)

    assert await _qty(session, 1) == 2
    assert await _qty(session, 2) == 2  # same material, so the other product drops too
    assert ("material", 1) in shared  # and gets re-pushed


async def test_orders_that_no_longer_need_making_are_not_counted(session, shared):
    await _order(session, 1, 3, marketplace_shipped_at=datetime.now(timezone.utc))
    cancelled = await _order(session, 1, 4)
    cancelled.status = OrderStatus.cancelled
    await session.flush()

    assert await _qty(session, 1) == 10


async def test_stock_on_the_shelf_covers_an_order_before_materials_do(session, pushes):
    await _material(session, 1, 10)
    await _product(session, 1, 1, stock=5)
    order = Order(status=OrderStatus.pending, order_placed_at=datetime.now(timezone.utc))
    session.add(order)
    await session.flush()
    session.add(OrderLine(order_id=order.id, product_id=1, ordered_qty=8))  # never allocated
    await session.flush()

    # 5 come off the shelf, 3 get made: nothing built is free, 7 more can be.
    assert await _qty(session, 1) == 7


async def test_waiting_orders_reserve_their_packaging(session, pushes):
    await _material(session, 1, 100)
    await _material(session, 2, 10)
    await _product(session, 1, 1, box_id=2)
    await _order(session, 1, 3)

    assert await _qty(session, 1) == 7


async def test_one_box_per_order_is_respected(session, pushes):
    await _material(session, 1, 100)
    await _material(session, 2, 10)
    await _product(session, 1, 1, box_id=2)
    order = await _order(session, 1, 3)
    session.add(OrderKittingOverride(order_id=order.id, material_id=2, qty_required=1))
    await session.flush()

    assert await _qty(session, 1) == 9


async def test_products_list_shows_the_same_figure_that_gets_pushed(session, shared):
    await _order(session, 1, 8)

    ctx = await products._ProductReadContext.build(session)
    read = products._read_product(await session.get(Product, 2), ctx)

    assert read.theoretical_max_sellable == 2
    assert read.max_buildable == 10  # what the materials could make is unchanged


async def test_variants_share_the_reduced_figure(session, pushes):
    await _material(session, 1, 10)
    await _product(session, 1, 1)
    for id, suffix in ((11, "A"), (12, "B")):
        session.add(ProductVariant(id=id, product_id=1, variant_name=suffix, sku_suffix=suffix))
    order = Order(status=OrderStatus.pending, order_placed_at=datetime.now(timezone.utc))
    session.add(order)
    await session.flush()
    session.add(OrderLine(order_id=order.id, product_id=1, variant_id=11, ordered_qty=8))
    await session.flush()
    await allocation.allocate_order(session, order)

    assert await listing_push.resolve_push_quantity(session, 1, 12) == 2
    variants = [await session.get(ProductVariant, id) for id in (11, 12)]
    bulk = await kitting.compute_max_sellable_bulk(session, 1, variants, {11: 10, 12: 10}, None, {11: 10, 12: 10})
    assert [bulk[v.id][4] for v in variants] == [2, 2]


async def test_shelf_stock_does_not_cover_a_product_that_must_be_personalised(session, pushes):
    await _material(session, 1, 10)
    await _product(session, 1, 1, stock=5)
    (await session.get(Product, 1)).personalisation = Personalisation.required
    await _order(session, 1, 8)

    # All 8 have to be made, leaving materials for 2, on top of the 5 on the shelf.
    assert await _qty(session, 1) == 7
