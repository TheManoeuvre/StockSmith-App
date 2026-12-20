"""Build-and-allocate from an order row (services/order_line_build.py): the fix for an order
the marketplace shows shipped but that has nothing allocated locally."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.material import LegacyMaterialCategory, Material, MaterialAdjustment, MaterialUnit
from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Product, ProductMaterial
from app.services import material_categories, order_line_build
from app.services.costing import recompute_material


async def _product(session, material_qty: int = 100, stock: int = 0) -> Product:
    category = await material_categories.find_or_create(session, "filament")
    material = Material(name="PLA", category=LegacyMaterialCategory.filament, category_id=category.id, unit=MaterialUnit.g)
    session.add(material)
    await session.flush()
    if material_qty:
        session.add(MaterialAdjustment(material_id=material.id, qty_delta=Decimal(material_qty), reason="seed"))
        await recompute_material(session, material.id)
    product = Product(name="Widget", sku="W-1", current_stock=stock, allocated_qty=0)
    session.add(product)
    await session.flush()
    session.add(ProductMaterial(product_id=product.id, material_id=material.id, qty_required=Decimal(1)))
    await session.commit()
    return product


async def _order(session, product: Product, qty: int, placed_days_ago: int = 0) -> OrderLine:
    order = Order(
        status=OrderStatus.pending,
        order_placed_at=datetime.now(timezone.utc) - timedelta(days=placed_days_ago),
        sync_issue="Etsy shows this order as shipped, but no units are allocated locally: check stock and allocate manually.",
    )
    order.lines = [OrderLine(ordered_qty=qty, product_id=product.id, needs_mapping=False)]
    session.add(order)
    await session.commit()
    return order.lines[0]


async def test_preview_suggests_shortfall_minus_free_stock(session):
    product = await _product(session, stock=1)
    line = await _order(session, product, qty=3)

    p = await order_line_build.preview(session, line)

    assert (p.shortfall, p.free_stock, p.suggested_qty, p.can_build) == (3, 1, 2, True)


async def test_builds_and_allocates_the_line_without_shipping(session):
    product = await _product(session)
    line = await _order(session, product, qty=2)

    await order_line_build.build_and_allocate(session, line, qty_built=2, qty_failed=0, notes=None)

    await session.refresh(line)
    await session.refresh(product)
    order = await session.get(Order, line.order_id)
    assert line.allocated_qty == 2 and line.shipped_qty == 0
    assert product.current_stock == 2 and product.allocated_qty == 2
    assert order.status == OrderStatus.allocated


async def test_this_line_gets_the_stock_before_an_older_order(session):
    product = await _product(session)
    older = await _order(session, product, qty=1, placed_days_ago=5)
    target = await _order(session, product, qty=1)

    await order_line_build.build_and_allocate(session, target, qty_built=1, qty_failed=0, notes=None)

    await session.refresh(older)
    await session.refresh(target)
    assert target.allocated_qty == 1
    assert older.allocated_qty == 0


async def test_zero_build_allocates_from_free_stock(session):
    product = await _product(session, stock=2)
    line = await _order(session, product, qty=2)

    await order_line_build.build_and_allocate(session, line, qty_built=0, qty_failed=0, notes=None)

    await session.refresh(line)
    assert line.allocated_qty == 2


async def test_zero_build_with_no_free_stock_is_refused(session):
    product = await _product(session)
    line = await _order(session, product, qty=1)

    with pytest.raises(HTTPException) as exc:
        await order_line_build.build_and_allocate(session, line, qty_built=0, qty_failed=0, notes=None)
    assert exc.value.status_code == 400


async def test_insufficient_materials_changes_nothing(session):
    product = await _product(session, material_qty=1)
    line = await _order(session, product, qty=3)

    with pytest.raises(HTTPException):
        await order_line_build.build_and_allocate(session, line, qty_built=3, qty_failed=0, notes=None)

    await session.refresh(line)
    await session.refresh(product)
    assert line.allocated_qty == 0 and product.current_stock == 0


async def test_product_without_a_bom_cannot_be_built(session):
    product = Product(name="Bare", sku="B-1", current_stock=0, allocated_qty=0)
    session.add(product)
    await session.commit()
    line = await _order(session, product, qty=1)

    p = await order_line_build.preview(session, line)
    assert p.can_build is False and p.reason
    with pytest.raises(HTTPException):
        await order_line_build.build_and_allocate(session, line, qty_built=1, qty_failed=0, notes=None)


async def test_shipped_order_is_refused(session):
    product = await _product(session)
    line = await _order(session, product, qty=1)
    order = await session.get(Order, line.order_id)
    order.status = OrderStatus.shipped
    await session.commit()

    with pytest.raises(HTTPException):
        await order_line_build.preview(session, line)
