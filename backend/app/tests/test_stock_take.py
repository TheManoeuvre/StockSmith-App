"""The stock take lifecycle (services/stock_takes.py).

The assertion that matters most is test_a_short_count_on_an_allocated_line_is_flagged: a
product with 10 on hand and 5 allocated, counted as the 5 loose units, lands *exactly* on
the floor the adjustment service checks. Nothing refuses it, so without the allocation rule
it applies as a clean count and silently writes off five real units that are boxed by the
door. Everything else here is ordinary lifecycle cover; that one is guarding against
invisible data loss.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models.general_settings import GeneralSettings
from app.models.material import Material, MaterialAdjustment, MaterialUnit
from app.models.material_category import MaterialCategory
from app.models.product import Personalisation, Product, ProductBundleItem, ProductMaterial
from app.models.product_stock_event import ProductStockEvent, ProductStockEventType
from app.models.stock_take import StockTake, StockTakeLine, StockTakeLineStatus, StockTakeStatus
from app.models.variant import ProductVariant
from app.schemas.stock_take import BulkLineCount, StockTakeScope
from app.services import stock_takes
from app.services.material_categories import legacy_value_for
from app.services.abc import compute_due_for_count
from app.tests.conftest import received_purchase

MATERIALS_ONLY = StockTakeScope(include_materials=True)
PRODUCTS_ONLY = StockTakeScope(include_products=True)
EVERYTHING = StockTakeScope(include_materials=True, include_products=True)


async def _settings(session) -> None:
    session.add(GeneralSettings(id=1))
    await session.flush()




async def _category(session, name: str) -> MaterialCategory:
    """The seeded category row of that name — conftest puts the original seven in place."""
    return (
        await session.execute(select(MaterialCategory).where(MaterialCategory.name == name))
    ).scalar_one()


async def _material(
    session,
    name="Grey Resin",
    qty=Decimal(0),
    category="resin",
    unit=MaterialUnit.ml,
    **kwargs,
) -> Material:
    row = await _category(session, category)
    m = Material(
        name=name,
        category=legacy_value_for(category),
        category_id=row.id,
        unit=unit,
        current_qty=qty,
        **kwargs,
    )
    session.add(m)
    await session.flush()
    # current_qty is derived from the adjustment ledger, so seed history to match rather
    # than relying on the column — recompute_material would otherwise reset it to zero.
    if qty:
        session.add(MaterialAdjustment(material_id=m.id, mode="adjust", qty_delta=qty, reason="opening"))
    await session.flush()
    return m


async def _product(session, name="Oak Coaster", stock=0, allocated=0, **kwargs) -> Product:
    p = Product(name=name, sku=f"SKU-{name}", current_stock=stock, allocated_qty=allocated, **kwargs)
    session.add(p)
    await session.flush()
    return p


async def _lines(session, take_id) -> list[StockTakeLine]:
    return list(
        (
            await session.execute(
                select(StockTakeLine).where(StockTakeLine.stock_take_id == take_id).order_by(StockTakeLine.id)
            )
        ).scalars()
    )


async def _count(session, take_id, line_id, qty):
    await stock_takes.set_line_counts(session, take_id, [BulkLineCount(line_id=line_id, counted_qty=qty)])


async def test_lines_carry_a_unit_cost_so_a_variance_can_be_priced(session):
    from app.routers.stock_takes import _read_take

    await _settings(session)
    resin = await _material(session, qty=Decimal(7), avg_unit_cost=Decimal("0.5"))
    costed = await _product(session, name="Costed")
    await _product(session, name="No BOM")
    # A blended running average, as left by a build that used a fallback, beats the BOM.
    await _product(session, name="Blended", avg_unit_cost=Decimal("3.25"))
    session.add(ProductMaterial(product_id=costed.id, material_id=resin.id, qty_required=Decimal(4)))
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, EVERYTHING)

    by_name = {line.name: line for line in (await _read_take(session, take)).lines}
    assert by_name["Grey Resin"].unit_cost == Decimal("0.5")
    assert by_name["Costed"].unit_cost == Decimal(2)
    assert by_name["Blended"].unit_cost == Decimal("3.25")
    # No BOM means cost isn't tracked — None, not zero.
    assert by_name["No BOM"].unit_cost is None


# --- scoping and start -----------------------------------------------------------------


async def test_start_snapshots_the_current_quantities(session):
    await _settings(session)
    await _material(session, qty=Decimal(7))
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    lines = await _lines(session, take.id)
    assert [Decimal(line.expected_qty) for line in lines] == [Decimal(7)]
    assert lines[0].status is StockTakeLineStatus.pending
    assert lines[0].counted_qty is None


async def test_a_product_with_variants_contributes_its_variants(session):
    await _settings(session)
    product = await _product(session)
    session.add_all(
        [
            ProductVariant(product_id=product.id, variant_name="Red", current_stock=3),
            ProductVariant(product_id=product.id, variant_name="Blue", current_stock=4),
        ]
    )
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)

    lines = await _lines(session, take.id)
    assert {line.variant_id is not None for line in lines} == {True}
    assert sorted(Decimal(line.expected_qty) for line in lines) == [Decimal(3), Decimal(4)]


async def test_bundles_are_never_counted(session):
    await _settings(session)
    component = await _product(session, "Component", stock=2)
    bundle = await _product(session, "Gift Set", is_bundle=True)
    session.add(ProductBundleItem(bundle_product_id=bundle.id, component_product_id=component.id, qty=1))
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)

    assert [line.product_id for line in await _lines(session, take.id)] == [component.id]


async def test_allocated_qty_is_snapshotted_for_products_only(session):
    await _settings(session)
    await _material(session, qty=Decimal(5))
    await _product(session, stock=10, allocated=4)
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, EVERYTHING)

    lines = await _lines(session, take.id)
    material_line = next(line for line in lines if line.material_id)
    product_line = next(line for line in lines if line.product_id)
    assert material_line.allocated_qty_at_start is None
    assert Decimal(product_line.allocated_qty_at_start) == Decimal(4)


async def test_scoping_by_category_and_overdue(session):
    await _settings(session)
    await _material(session, "Resin", qty=Decimal(5))
    await _material(session, "Boxes", qty=Decimal(5), category="packaging")
    await session.commit()

    by_category = await stock_takes.preview_scope(
        session,
        StockTakeScope(
            include_materials=True, material_category_ids=[(await _category(session, "packaging")).id]
        ),
    )
    assert by_category.candidate_count == 1

    # Everything stocked is due on a database with no counting history, so overdue_only
    # is a no-op here — the point is that it doesn't accidentally exclude everything.
    overdue = await stock_takes.preview_scope(
        session, StockTakeScope(include_materials=True, overdue_only=True)
    )
    assert overdue.candidate_count == 2


async def test_an_empty_scope_is_refused_rather_than_creating_a_take_with_no_lines(session):
    await _settings(session)
    await session.commit()

    with pytest.raises(HTTPException):
        await stock_takes.create_stock_take(session, MATERIALS_ONLY)


async def test_overlapping_takes_warn_and_proceed(session):
    """A *partial* overlap is a soft lock: reported, never enforced."""
    await _settings(session)
    await _material(session, qty=Decimal(5))  # category "resin"
    await session.commit()
    resin_only = StockTakeScope(
        include_materials=True,
        material_category_ids=[(await _category(session, "resin")).id],
    )
    first, _ = await stock_takes.create_stock_take(session, resin_only)

    # A wider scope that catches the same material — overlapping, but not the same scope.
    second, warnings = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    assert second.id != first.id
    assert len(await _lines(session, second.id)) == 1
    assert [w.other_stock_take_id for w in warnings] == [first.id]


async def test_a_second_open_take_on_the_identical_scope_is_refused(session):
    """An exact-scope duplicate is the start-flow double-fire (seen 2026-09-02); block it."""
    await _settings(session)
    await _material(session, qty=Decimal(5))
    await session.commit()
    first, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    with pytest.raises(HTTPException) as exc:
        await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    assert exc.value.status_code == 409
    assert f"#{first.id}" in exc.value.detail

    # Once the first take is closed, the same scope is allowed again.
    first.status = StockTakeStatus.closed
    await session.commit()
    again, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    assert again.id != first.id


# --- the unmoved (low risk) mark --------------------------------------------------------
#
# A line marked unmoved is one the ledgers say nothing has happened to since it was last
# counted. It should already be at the figure on the sheet, so it is a quick confirmation
# rather than a real count, and the sheet highlights it as such.


WEEK_AGO = datetime.now(timezone.utc) - timedelta(days=7)


async def test_an_item_with_a_quiet_ledger_is_marked_unmoved(session):
    await _settings(session)
    material = await _material(session, qty=Decimal(7))
    # The opening adjustment _material writes predates the count, so it is not movement
    # since — which is the whole comparison being made here.
    material.last_stock_take_at = datetime.now(timezone.utc)
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    line = (await _lines(session, take.id))[0]
    assert line.unmoved_since is not None


async def test_an_item_that_has_never_been_counted_is_not_marked(session):
    await _settings(session)
    await _material(session, qty=Decimal(7))
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    # Never counted is the opposite of low risk, however quiet the ledger.
    assert (await _lines(session, take.id))[0].unmoved_since is None


async def test_an_adjustment_since_the_last_count_clears_the_mark(session):
    await _settings(session)
    material = await _material(session, qty=Decimal(7))
    material.last_stock_take_at = WEEK_AGO
    session.add(MaterialAdjustment(material_id=material.id, mode="adjust", qty_delta=Decimal(-2), reason="breakage"))
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    assert (await _lines(session, take.id))[0].unmoved_since is None


async def test_a_delivery_since_the_last_count_clears_the_mark(session):
    await _settings(session)
    material = await _material(session, qty=Decimal(7))
    material.last_stock_take_at = WEEK_AGO
    await received_purchase(session, material.id, qty=Decimal(4), total_cost=Decimal(10))
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    assert (await _lines(session, take.id))[0].unmoved_since is None


async def test_a_set_adjustment_is_a_count_not_a_movement(session):
    """A "set" restarts the counting clock, so its own row must not then read as movement
    past that clock — otherwise every item would lose the mark the moment it was counted."""
    await _settings(session)
    # No opening qty, so the set adjustment below is the only row in this material's ledger.
    material = await _material(session)
    material.last_stock_take_at = WEEK_AGO
    session.add(MaterialAdjustment(material_id=material.id, mode="set", qty_delta=Decimal(8), target_qty=Decimal(8), reason="count"))
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    assert (await _lines(session, take.id))[0].unmoved_since is not None


async def test_movement_is_read_per_variant_not_per_product(session):
    await _settings(session)
    product = await _product(session)
    red = ProductVariant(product_id=product.id, variant_name="Red", current_stock=3, last_stock_take_at=WEEK_AGO)
    blue = ProductVariant(product_id=product.id, variant_name="Blue", current_stock=4, last_stock_take_at=WEEK_AGO)
    session.add_all([red, blue])
    await session.flush()
    session.add(
        ProductStockEvent(
            product_id=product.id,
            variant_id=red.id,
            event_type=ProductStockEventType.order_fulfillment,
            qty_delta=-1,
            running_balance=3,
        )
    )
    await session.commit()

    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)

    marks = {line.variant_id: line.unmoved_since for line in await _lines(session, take.id)}
    assert marks[red.id] is None
    assert marks[blue.id] is not None


async def test_counting_an_item_leaves_it_unmoved_for_the_next_take(session, pushes):
    """The round trip: approving a take dates the items it counted and writes the set
    adjustments behind those counts, and neither may read as movement afterwards."""
    await _settings(session)
    await _material(session, qty=Decimal(7))
    await _product(session, stock=5)
    await session.commit()

    first, _ = await stock_takes.create_stock_take(session, EVERYTHING)
    for line in await _lines(session, first.id):
        await _count(session, first.id, line.id, Decimal(line.expected_qty))
    await stock_takes.approve_stock_take(session, first.id)

    second, _ = await stock_takes.create_stock_take(session, EVERYTHING)

    assert all(line.unmoved_since is not None for line in await _lines(session, second.id))


# --- approve ---------------------------------------------------------------------------


async def test_a_plain_variance_is_applied(session, pushes):
    await _settings(session)
    material = await _material(session, qty=Decimal(10))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(8))

    counts = await stock_takes.approve_stock_take(session, take.id)

    assert (counts.applied, counts.conflicts, counts.skipped) == (1, 0, 0)
    await session.refresh(material)
    assert Decimal(material.current_qty) == Decimal(8)
    await session.refresh(line)
    assert line.status is StockTakeLineStatus.applied
    assert line.material_adjustment_id is not None
    assert material.last_stock_take_id == take.id


async def test_a_blank_line_is_skipped_and_not_re_dated(session, pushes):
    """The rule most likely to regress: leaving a line blank asserts nothing about it."""
    await _settings(session)
    material = await _material(session, qty=Decimal(10))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    counts = await stock_takes.approve_stock_take(session, take.id)

    assert (counts.applied, counts.skipped) == (0, 1)
    await session.refresh(material)
    assert Decimal(material.current_qty) == Decimal(10)
    assert material.last_stock_take_at is None
    assert (await _lines(session, take.id))[0].status is StockTakeLineStatus.skipped


async def test_a_confirming_count_still_dates_the_item(session, pushes):
    """Zero delta, but it was counted — that is the whole reason a zero-delta set is legal."""
    await _settings(session)
    material = await _material(session, qty=Decimal(10))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(10))

    await stock_takes.approve_stock_take(session, take.id)

    await session.refresh(material)
    assert material.last_stock_take_at is not None
    assert await compute_due_for_count(session) == []


async def test_movement_since_the_snapshot_is_flagged_not_applied(session, pushes):
    await _settings(session)
    material = await _material(session, qty=Decimal(10))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(8))
    # Something consumes stock mid-count.
    session.add(MaterialAdjustment(material_id=material.id, mode="adjust", qty_delta=Decimal(-3), reason="build"))
    from app.services.costing import recompute_material

    await recompute_material(session, material.id)
    await session.commit()

    counts = await stock_takes.approve_stock_take(session, take.id)

    assert (counts.applied, counts.conflicts) == (0, 1)
    await session.refresh(material)
    assert Decimal(material.current_qty) == Decimal(7)  # untouched by the take
    await session.refresh(line)
    assert line.status is StockTakeLineStatus.conflict
    assert "moved since" in line.conflict_reason
    assert material.last_stock_take_at is None


async def test_a_short_count_on_an_allocated_line_is_flagged(session, pushes):
    """The silent write-off.

    10 on hand, 5 allocated and boxed by the door. Counting the 5 loose units gives a total
    of 5, which is exactly the allocated floor — create_stock_adjustment accepts it, and
    without this rule the take reports success while destroying five real units.
    """
    await _settings(session)
    product = await _product(session, stock=10, allocated=5)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(5))

    counts = await stock_takes.approve_stock_take(session, take.id)

    assert (counts.applied, counts.conflicts) == (0, 1)
    await session.refresh(product)
    assert product.current_stock == 10, "boxed-but-unshipped stock was written off"
    await session.refresh(line)
    assert line.status is StockTakeLineStatus.conflict
    assert "allocated to open orders" in line.conflict_reason
    # Written for a person to read, so quantities lose the Decimal scale they're stored
    # with. Without _qty this says "counted 5.0000 against 10.0000 expected".
    assert "counted 5 against 10 expected" in line.conflict_reason
    assert "5 units are" in line.conflict_reason


async def test_a_short_count_with_no_allocation_still_applies(session, pushes):
    """The rule must not quietly turn every variance into manual review."""
    await _settings(session)
    product = await _product(session, stock=10, allocated=0)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(6))

    counts = await stock_takes.approve_stock_take(session, take.id)

    assert (counts.applied, counts.conflicts) == (1, 0)
    await session.refresh(product)
    assert product.current_stock == 6


async def test_a_count_above_expected_on_an_allocated_line_applies(session, pushes):
    """Finding more than expected raises no question about picked stock."""
    await _settings(session)
    product = await _product(session, stock=10, allocated=5)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(12))

    counts = await stock_takes.approve_stock_take(session, take.id)

    assert counts.applied == 1
    await session.refresh(product)
    assert product.current_stock == 12


async def test_one_flagged_line_does_not_stop_the_others(session, pushes):
    """Mixed take: each line is decided independently and the take still closes."""
    await _settings(session)
    await _material(session, "Resin", qty=Decimal(10))
    flagged = await _product(session, "Boxed", stock=10, allocated=5)
    clean = await _product(session, "Clean", stock=4)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, EVERYTHING)
    lines = {line.id: line for line in await _lines(session, take.id)}
    for line_id, line in lines.items():
        if line.material_id:
            await _count(session, take.id, line_id, Decimal(9))
        elif line.product_id == flagged.id:
            await _count(session, take.id, line_id, Decimal(5))
        else:
            await _count(session, take.id, line_id, Decimal(3))

    counts = await stock_takes.approve_stock_take(session, take.id)

    assert (counts.applied, counts.conflicts) == (2, 1)
    await session.refresh(clean)
    await session.refresh(flagged)
    assert clean.current_stock == 3
    assert flagged.current_stock == 10


async def test_approving_closes_the_take_even_with_conflicts_outstanding(session, pushes):
    await _settings(session)
    await _product(session, stock=10, allocated=5)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(5))

    await stock_takes.approve_stock_take(session, take.id)

    await session.refresh(take)
    assert take.status is StockTakeStatus.closed
    assert take.closed_at is not None
    assert len(await stock_takes.unresolved_variances(session)) == 1


async def test_approve_is_idempotent(session, pushes):
    await _settings(session)
    product = await _product(session, stock=10)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(7))
    await stock_takes.approve_stock_take(session, take.id)

    second = await stock_takes.approve_stock_take(session, take.id)

    assert (second.applied, second.conflicts, second.skipped) == (0, 0, 0)
    await session.refresh(product)
    assert product.current_stock == 7


# --- resolving -------------------------------------------------------------------------


async def _flagged_take(session):
    product = await _product(session, stock=10, allocated=5)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(5))
    await stock_takes.approve_stock_take(session, take.id)
    return take, (await _lines(session, take.id))[0], product


async def test_accept_system_discards_the_count(session, pushes):
    await _settings(session)
    take, line, product = await _flagged_take(session)

    await stock_takes.resolve_line(session, take.id, line.id, "accept_system")

    await session.refresh(line)
    await session.refresh(product)
    assert line.status is StockTakeLineStatus.accepted_system
    assert product.current_stock == 10
    assert await stock_takes.unresolved_variances(session) == []


async def test_accept_counted_applies_it_after_all(session, pushes):
    await _settings(session)
    take, line, product = await _flagged_take(session)

    await stock_takes.resolve_line(session, take.id, line.id, "accept_counted")

    await session.refresh(line)
    await session.refresh(product)
    assert line.status is StockTakeLineStatus.applied
    assert product.current_stock == 5
    assert await stock_takes.unresolved_variances(session) == []


async def test_reset_on_a_closed_take_becomes_skipped(session, pushes):
    """No sheet to re-enter it in, so it means "leave it, I'll count it next time" — the
    item keeps its old date and stays due."""
    await _settings(session)
    take, line, product = await _flagged_take(session)

    await stock_takes.resolve_line(session, take.id, line.id, "reset")

    await session.refresh(line)
    await session.refresh(product)
    assert line.status is StockTakeLineStatus.skipped
    assert line.counted_qty is None
    assert product.current_stock == 10
    assert product.last_stock_take_at is None


async def test_reset_on_an_open_take_returns_the_line_to_pending(session, pushes):
    await _settings(session)
    await _product(session, stock=10)
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, PRODUCTS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(7))

    await stock_takes.resolve_line(session, take.id, line.id, "reset")

    await session.refresh(line)
    assert line.status is StockTakeLineStatus.pending
    assert line.counted_qty is None


# --- counting and housekeeping ---------------------------------------------------------


async def test_counts_are_validated_against_the_unit(session):
    """Reuses validate_qty_for_unit, so an `each` material refuses a fraction here for the
    same reason it does anywhere else."""
    await _settings(session)
    await _material(session, "Screws", category="hardware", unit=MaterialUnit.each, qty=Decimal(10))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    line = (await _lines(session, take.id))[0]

    with pytest.raises(HTTPException):
        await _count(session, take.id, line.id, Decimal("2.5"))


async def test_clearing_a_count_returns_the_line_to_pending(session):
    await _settings(session)
    await _material(session, qty=Decimal(5))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    line = (await _lines(session, take.id))[0]
    await _count(session, take.id, line.id, Decimal(4))
    assert (await _lines(session, take.id))[0].status is StockTakeLineStatus.counted

    await _count(session, take.id, line.id, None)

    refreshed = (await _lines(session, take.id))[0]
    assert refreshed.status is StockTakeLineStatus.pending
    assert refreshed.counted_qty is None


async def test_counting_on_a_closed_take_is_refused(session, pushes):
    await _settings(session)
    await _material(session, qty=Decimal(5))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    line = (await _lines(session, take.id))[0]
    await stock_takes.approve_stock_take(session, take.id)

    with pytest.raises(HTTPException):
        await _count(session, take.id, line.id, Decimal(4))


async def test_an_open_take_can_be_abandoned_but_a_closed_one_cannot(session, pushes):
    await _settings(session)
    await _material(session, qty=Decimal(5))
    await session.commit()
    take, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)

    await stock_takes.delete_stock_take(session, take.id)
    assert await session.get(StockTake, take.id) is None

    second, _ = await stock_takes.create_stock_take(session, MATERIALS_ONLY)
    await stock_takes.approve_stock_take(session, second.id)
    with pytest.raises(HTTPException):
        await stock_takes.delete_stock_take(session, second.id)


def test_quantities_in_conflict_reasons_read_as_people_write_them():
    """Decimal keeps the scale it was stored with, and so does format spec "g", so these
    sentences otherwise carry "10.0000" where someone wrote "10". normalize() alone is not
    the fix — it turns 10 into 1E+1."""
    from app.services.stock_takes import _qty

    assert _qty(Decimal("10.0000")) == "10"
    assert _qty(Decimal("2.5000")) == "2.5"
    assert _qty(Decimal("0.0000")) == "0"
    assert _qty(Decimal("12.3400")) == "12.34"
    assert _qty(Decimal("1E+1")) == "10"


async def test_made_to_order_products_are_not_offered_for_counting(session):
    """Built against an order, never held — so there is no shelf, and no line for one.

    The exclusion is product-level and its variants follow, which is the point: a
    made-to-order product with eight colourways would otherwise put eight lines on every
    count sheet asking someone to go and look at a space where nothing is kept.
    """
    from app.models.product import Product
    from app.models.variant import ProductVariant
    from app.schemas.stock_take import StockTakeScope
    from app.services.stock_takes import resolve_candidates

    held = Product(name="Held Product", sku="SKU-HELD", current_stock=0, allocated_qty=0)
    to_order = Product(name="Bespoke Product", sku="SKU-MTO", personalisation=Personalisation.required, current_stock=0, allocated_qty=0)
    session.add_all([held, to_order])
    await session.flush()
    session.add_all(
        [
            ProductVariant(product_id=to_order.id, variant_name="Red", is_active=True),
            ProductVariant(product_id=to_order.id, variant_name="Blue", is_active=True),
        ]
    )
    await session.commit()

    candidates = await resolve_candidates(
        session, StockTakeScope(include_materials=False, include_products=True)
    )

    assert [c.name for c in candidates] == ["Held Product"]


async def test_the_sheet_is_arranged_the_way_the_stock_is(session):
    """Products by category then parent SKU then variant; materials by category then type.

    Counting is walking, and a flat alphabetical list interleaves every category of
    material and separates a product from its own variants. The order is asserted whole
    here because it is the feature — the three read paths (count sheet, CSV, standing
    variances) all come through group_lines precisely so they cannot drift apart.
    """
    from app.models.material_type import MaterialType
    from app.models.product import Product
    from app.models.product_category import ProductCategory
    from app.models.variant import ProductVariant
    from app.schemas.stock_take import StockTakeScope
    from app.services.stock_takes import create_stock_take, group_lines

    session.add(GeneralSettings(id=1))
    coasters = ProductCategory(name="Coaster")
    keyrings = ProductCategory(name="Keyring")
    pla = MaterialType(name="PLA")
    petg = MaterialType(name="PETG")
    session.add_all([coasters, keyrings, pla, petg])
    await session.flush()

    # Deliberately created in an order that is neither alphabetical nor grouped, so a pass
    # that leaned on row ids would come out looking like this input rather than the sheet.
    await _material(session, "Boxes", category="packaging", unit=MaterialUnit.each)
    await _material(session, "Black", category="filament", unit=MaterialUnit.g, material_type_id=pla.id)
    await _material(session, "Clear", category="filament", unit=MaterialUnit.g, material_type_id=petg.id)
    keyring = Product(name="Round Keyring", sku="KEY-1", product_category_id=keyrings.id, current_stock=0)
    coaster = Product(name="Slate Coaster", sku="COA-1", product_category_id=coasters.id, current_stock=0)
    session.add_all([keyring, coaster])
    await session.flush()
    session.add_all(
        [
            ProductVariant(product_id=coaster.id, variant_name="Square", is_active=True),
            ProductVariant(product_id=coaster.id, variant_name="Round", is_active=True),
        ]
    )
    await session.commit()

    take, _ = await create_stock_take(
        session, StockTakeScope(include_materials=True, include_products=True)
    )
    lines = await _lines_of(session, take.id)
    materials, products, variants = await _lookups_for(session, lines)

    grouped = group_lines(lines, materials, products, variants)

    assert [(g.section, g.group, g.subgroup, g.name) for g in grouped] == [
        # Products first. Coaster before Keyring by category; the coaster's variants sit
        # together under its parent SKU, alphabetically.
        ("Products", "Coaster", "COA-1", "Slate Coaster (Round)"),
        ("Products", "Coaster", "COA-1", "Slate Coaster (Square)"),
        ("Products", "Keyring", "KEY-1", "Round Keyring"),
        # Then materials, in the configured category order rather than alphabetically:
        # filament sorts before packaging because that is how the categories are ordered
        # under Settings, which is the order the materials list shows. PETG before PLA
        # within filament, on the material type.
        ("Materials", "filament", "PETG", "Clear"),
        ("Materials", "filament", "PLA", "Black"),
        ("Materials", "packaging", "", "Boxes"),
    ]


async def _lines_of(session, take_id):
    from app.models.stock_take import StockTakeLine

    return list(
        (
            await session.execute(
                select(StockTakeLine).where(StockTakeLine.stock_take_id == take_id).order_by(StockTakeLine.id)
            )
        ).scalars()
    )


async def _lookups_for(session, lines):
    from app.services.csv_io import _stock_take_lookups

    return await _stock_take_lookups(session, lines)


async def test_reading_a_take_eager_loads_material_type(session):
    """group_lines reads Material.material_type_name for the sub-group heading. The two
    lookup helpers re-select the materials in a fresh statement, so without an explicit
    selectinload that read is a lazy load mid-iteration — which async SQLAlchemy answers
    with MissingGreenlet, 500-ing every take that includes a material with a material type
    set (i.e. any filament count).
    """
    from app.models.material_type import MaterialType
    from app.routers.stock_takes import _name_lookups
    from app.schemas.stock_take import StockTakeScope
    from app.services.csv_io import _stock_take_lookups
    from app.services.stock_takes import create_stock_take, group_lines

    session.add(GeneralSettings(id=1))
    pla = MaterialType(name="PLA")
    session.add(pla)
    await session.flush()
    black = await _material(
        session, "Black", category="filament", unit=MaterialUnit.g, material_type_id=pla.id
    )

    take, _ = await create_stock_take(session, StockTakeScope(include_materials=True))
    await session.commit()
    lines = await _lines_of(session, take.id)

    from sqlalchemy import inspect as sa_inspect

    for lookups in (_name_lookups, _stock_take_lookups):
        session.expire(black, ["material_type"])
        materials, _, _ = await lookups(session, lines)
        m = materials[black.id]
        # The lookup's own select must have eager-loaded material_type; if it's still
        # unloaded, group_lines' read of material_type_name is a lazy load, which async
        # SQLAlchemy raises MissingGreenlet for (the 500 on every filament take).
        assert "material_type" not in sa_inspect(m).unloaded
        grouped = group_lines(lines, materials, {}, {})
        assert any(g.subgroup == "PLA" for g in grouped)


async def test_reading_a_take_eager_loads_product_category(session):
    """group_lines reads Product.product_category_name for the group heading. Product's
    product_category relationship has no lazy="selectin", so a lookup helper that re-selects
    the products without an explicit selectinload turns that read into a lazy load
    mid-iteration — MissingGreenlet, 500-ing every take that includes a categorised product.
    csv_io._stock_take_lookups already guarded this; routers._name_lookups did not.
    """
    from sqlalchemy import inspect as sa_inspect

    from app.models.product import Product
    from app.models.product_category import ProductCategory
    from app.routers.stock_takes import _name_lookups
    from app.schemas.stock_take import StockTakeScope
    from app.services.csv_io import _stock_take_lookups
    from app.services.stock_takes import create_stock_take, group_lines

    session.add(GeneralSettings(id=1))
    category = ProductCategory(name="Coaster")
    session.add(category)
    await session.flush()
    coaster = Product(name="Slate Coaster", sku="COA-1", product_category_id=category.id, current_stock=0)
    session.add(coaster)
    await session.commit()

    take, _ = await create_stock_take(session, StockTakeScope(include_products=True))
    await session.commit()
    lines = await _lines_of(session, take.id)

    for lookups in (_name_lookups, _stock_take_lookups):
        session.expire(coaster, ["product_category"])
        _, products, _ = await lookups(session, lines)
        p = products[coaster.id]
        assert "product_category" not in sa_inspect(p).unloaded
        grouped = group_lines(lines, {}, products, {})
        assert any(g.group == "Coaster" for g in grouped)
