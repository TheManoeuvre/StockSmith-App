"""Personalised order lines: blank stock never fills them, and custom units are never resold."""

from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.material import Material, MaterialAdjustment
from app.models.order import Order, OrderLine, OrderStatus
from app.models.order_return import ReturnDisposition
from app.models.product import Personalisation, Product, ProductMaterial
from app.schemas.order_return import LineCancellationDecision
from app.services import allocation, order_line_build, order_personalisation, returns
from app.services.builds import create_build


async def _product(session, setting, stock=0):
    product = Product(name="Coaster", sku=f"C-{setting.value}", personalisation=setting, current_stock=stock, allocated_qty=0)
    material = Material(name=f"Slate {setting.value}", category="other", unit="each", current_qty=Decimal(100))
    session.add_all([product, material])
    await session.flush()
    session.add(MaterialAdjustment(material_id=material.id, qty_delta=Decimal(100), reason="opening"))
    session.add(ProductMaterial(product_id=product.id, material_id=material.id, qty_required=Decimal(1)))
    await session.commit()
    return product


async def _line(session, product, qty=1, personalised=False):
    order = Order()
    session.add(order)
    await session.flush()
    line = OrderLine(order_id=order.id, product_id=product.id, ordered_qty=qty, personalised=personalised)
    session.add(line)
    await session.flush()
    await allocation.allocate_order(session, order)
    await session.commit()
    return order, line


async def test_blank_stock_never_fills_a_personalised_line(session):
    product = await _product(session, Personalisation.optional, stock=5)
    _, plain = await _line(session, product)
    _, custom = await _line(session, product, personalised=True)
    assert (plain.allocated_qty, custom.allocated_qty) == (1, 0)


async def test_stock_build_is_refused_for_a_required_product(session):
    product = await _product(session, Personalisation.required)
    with pytest.raises(HTTPException):
        await create_build(session, product.id, None, qty_built=1, notes=None)


async def test_build_goes_to_the_chosen_order_not_the_oldest(session):
    product = await _product(session, Personalisation.required)
    _, older = await _line(session, product)
    _, newer = await _line(session, product, qty=2)
    with pytest.raises(HTTPException):
        await order_line_build.build_and_allocate(session, newer, 3, 0, None)
    await order_line_build.build_and_allocate(session, newer, 2, 0, None)
    await session.refresh(older)
    await session.refresh(newer)
    assert (older.allocated_qty, newer.allocated_qty, newer.custom_qty) == (0, 2, 2)


async def test_a_failed_run_can_be_recorded_against_an_order(session):
    product = await _product(session, Personalisation.required)
    _, line = await _line(session, product)
    build = await order_line_build.build_and_allocate(session, line, 0, 1, None)
    assert build is not None and line.allocated_qty == 0


async def test_cancelling_writes_the_custom_unit_off(session):
    product = await _product(session, Personalisation.optional, stock=2)
    order, line = await _line(session, product, personalised=True)
    await order_personalisation.personalise_from_stock(session, line, 1)
    decision = LineCancellationDecision(order_line_id=line.id, product_disposition=ReturnDisposition.return_to_stock)
    await returns.process_cancellation(session, order, [decision], None)
    await session.commit()
    await session.refresh(product)
    assert (product.current_stock, product.allocated_qty, line.custom_qty) == (1, 0, 0)


async def test_a_returned_personalised_item_is_not_restocked(session):
    product = await _product(session, Personalisation.required)
    order, line = await _line(session, product)
    await order_line_build.build_and_allocate(session, line, 1, 0, None)
    await allocation.ship_order(session, order)
    decision = LineCancellationDecision(
        order_line_id=line.id,
        product_disposition=ReturnDisposition.return_to_stock,
        kitting_disposition=ReturnDisposition.scrap,
    )
    await returns.process_cancellation(session, order, [decision], None)
    await session.commit()
    await session.refresh(product)
    assert product.current_stock == 0


async def test_unassign_back_to_stock_keeps_the_unit(session):
    product = await _product(session, Personalisation.optional, stock=1)
    _, line = await _line(session, product, personalised=True)
    await order_personalisation.personalise_from_stock(session, line, 1)
    await allocation.deallocate_line(session, line, 1, keep_custom=True)
    assert (product.current_stock, product.allocated_qty, line.custom_qty) == (1, 0, 0)


async def test_reassign_moves_the_unit_to_another_order(session):
    product = await _product(session, Personalisation.required)
    first_order, first = await _line(session, product)
    second_order, second = await _line(session, product)
    await order_line_build.build_and_allocate(session, first, 1, 0, None)
    await order_personalisation.reassign(session, first, second, 1)
    assert (first.custom_qty, second.custom_qty, product.current_stock, product.allocated_qty) == (0, 1, 1, 1)
    assert (first_order.status, second_order.status) == (OrderStatus.pending, OrderStatus.allocated)


async def test_ticking_releases_blank_stock_already_reserved(session):
    product = await _product(session, Personalisation.optional, stock=1)
    _, line = await _line(session, product)
    await order_personalisation.set_personalised(session, line, True)
    assert (line.allocated_qty, product.allocated_qty, product.current_stock) == (0, 0, 1)
    targets = await order_personalisation.list_build_targets(session, product.id, None)
    assert [t.line_id for t in targets] == [line.id]
