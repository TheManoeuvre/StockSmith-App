"""What open orders are still owed, so it isn't offered for sale a second time.

A line with no stock allocated to it reserves nothing on its own: build materials leave stock
when a build is recorded, and packaging is only reserved once a unit is allocated. Without this,
materials for 10 units and 8 orders waiting to be made still advertises 10.

Computed on read rather than stored, so there's no reservation ledger to drift. It only affects
the sellable figures (what is pushed to a marketplace); "max buildable" still says what the
materials could make, which is what someone about to build those orders needs.

Known limit: a fallback material's own owed quantity isn't taken out of the pool it lends to
other materials (material_substitutes.FALLBACK_POOL_BY_MATERIAL_SQL).
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.kitting import ProductKittingMaterial
from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Personalisation, Product, ProductMaterial
from app.models.variant import ProductVariant
from app.services import buildability, listing_push

UnitKey = tuple[int, int | None]


def _outstanding(line: OrderLine) -> int:
    return line.ordered_qty - line.allocated_qty - line.short_shipped_qty


@dataclass
class OpenDemand:
    # Outstanding units that finished stock already on the shelf would cover.
    covered_by_stock: dict[UnitKey, int] = field(default_factory=dict)
    # material_id -> (free now, free once open purchases land), after what's owed. Only holds
    # materials something is owed from.
    build_materials: dict[int, tuple[Decimal, Decimal]] = field(default_factory=dict)
    packaging_materials: dict[int, tuple[Decimal, Decimal]] = field(default_factory=dict)
    base_boms: dict[int, dict[int, Decimal]] = field(default_factory=dict)
    base_kitting_boms: dict[int, dict[int, Decimal]] = field(default_factory=dict)

    def free_stock(self, product_id: int, variant_id: int | None, free: int) -> int:
        return free - self.covered_by_stock.get((product_id, variant_id), 0)

    def product_free_stock(self, product_id: int, free: int) -> int:
        """free_stock for a product's total across all its variants."""
        return free - sum(qty for (pid, _), qty in self.covered_by_stock.items() if pid == product_id)

    def cap_buildable(
        self, bom: dict[int, Decimal], buildable: int | None, expected: int | None
    ) -> tuple[int | None, int | None]:
        return _cap(self.build_materials, bom, buildable, expected)

    def cap_packaging(
        self, bom: dict[int, Decimal], capacity: int | None, expected: int | None
    ) -> tuple[int | None, int | None]:
        return _cap(self.packaging_materials, bom, capacity, expected)


def _cap(
    owed: dict[int, tuple[Decimal, Decimal]], bom: dict[int, Decimal], now: int | None, expected: int | None
) -> tuple[int | None, int | None]:
    for material_id, qty in bom.items():
        if material_id not in owed or qty <= 0:
            continue
        available, available_expected = owed[material_id]
        if now is not None:
            now = min(now, max(0, int(available // qty)))
        if expected is not None:
            expected = min(expected, max(0, int(available_expected // qty)))
    return now, expected


def bom_quantities(lines: Iterable) -> dict[int, Decimal]:
    """Resolved BOM lines as material_id -> qty per unit (two lines can share a material)."""
    totals: dict[int, Decimal] = {}
    for line in lines:
        totals[line.material_id] = totals.get(line.material_id, Decimal(0)) + line.qty_required
    return totals


async def load(session: AsyncSession) -> OpenDemand:
    # Imported here: kitting imports this module lazily, so this avoids a cycle.
    from app.services import kitting

    lines = list(
        (
            await session.execute(
                select(OrderLine)
                .join(Order, OrderLine.order_id == Order.id)
                .where(
                    OrderLine.allocated_qty + OrderLine.short_shipped_qty < OrderLine.ordered_qty,
                    OrderLine.needs_mapping.is_(False),
                    OrderLine.product_id.is_not(None),
                    Order.status.not_in([OrderStatus.cancelled, OrderStatus.shipped]),
                    # Already sent according to the marketplace: nothing left to make.
                    Order.marketplace_shipped_at.is_(None),
                )
            )
        ).scalars()
    )
    demand = OpenDemand()
    if not lines:
        return demand

    units: dict[UnitKey, int] = {}
    for line in lines:
        key = (line.product_id, line.variant_id)
        units[key] = units.get(key, 0) + _outstanding(line)

    product_ids = {product_id for product_id, _ in units}
    rows = await session.execute(select(ProductMaterial))
    for row in rows.scalars():
        demand.base_boms.setdefault(row.product_id, {})[row.material_id] = Decimal(row.qty_required)

    for row in (await session.execute(select(ProductKittingMaterial))).scalars():
        demand.base_kitting_boms.setdefault(row.product_id, {})[row.material_id] = Decimal(row.qty_required)

    build_owed: dict[int, Decimal] = {}
    products = list((await session.execute(select(Product).where(Product.id.in_(product_ids)))).scalars())
    stock = {(p.id, None): p.current_stock - p.allocated_qty for p in products}
    # Stock on the shelf can never fill an order for one of these: every unit is made for it.
    made_per_order = {p.id for p in products if p.personalisation == Personalisation.required}
    stock.update(
        {
            (v.product_id, v.id): v.current_stock - v.allocated_qty
            for v in (
                await session.execute(select(ProductVariant).where(ProductVariant.product_id.in_(product_ids)))
            ).scalars()
        }
    )
    for (product_id, variant_id), qty in units.items():
        free = 0 if product_id in made_per_order else stock.get((product_id, variant_id), 0)
        covered = min(qty, max(0, free))
        if covered:
            demand.covered_by_stock[(product_id, variant_id)] = covered
        to_build = qty - covered
        if not to_build:
            continue
        if variant_id is None:
            bom = demand.base_boms.get(product_id, {})
        else:
            bom = bom_quantities(await buildability.get_resolved_variant_bom(session, product_id, variant_id))
        for material_id, per_unit in bom.items():
            build_owed[material_id] = build_owed.get(material_id, Decimal(0)) + per_unit * to_build

    # Packaging: what the order needs once everything outstanding is allocated, less what is
    # reserved for it already. Going through the order's own requirement keeps overrides such
    # as "one box per order" right.
    packaging_owed: dict[int, Decimal] = {}
    for order_id in {line.order_id for line in lines}:
        order_lines = list(
            (await session.execute(select(OrderLine).where(OrderLine.order_id == order_id))).scalars()
        )
        needed = await kitting._compute_kitting_requirement(
            session, order_id, order_lines, lambda l: l.ordered_qty - l.shipped_qty - l.short_shipped_qty
        )
        reserved = await kitting._compute_kitting_requirement(
            session, order_id, order_lines, lambda l: l.allocated_qty - l.shipped_qty
        )
        for material_id, qty in needed.items():
            extra = qty - reserved.get(material_id, Decimal(0))
            if extra > 0:
                packaging_owed[material_id] = packaging_owed.get(material_id, Decimal(0)) + extra

    await _fill_available(
        session, demand.build_materials, build_owed, buildability._MATERIAL_STOCK_FOR_BUILDABILITY_SQL,
        # Build capacity counts gross on-hand; see buildability._fill_line_buildability.
        lambda m: Decimal(m.current_qty),
    )
    await _fill_available(
        session, demand.packaging_materials, packaging_owed, kitting._MATERIAL_STOCK_FOR_CAPACITY_SQL,
        lambda m: Decimal(m.current_qty) - Decimal(m.allocated_qty),
    )
    return demand


async def _fill_available(session, target, owed, stock_sql, on_hand) -> None:
    if not owed:
        return
    for m in await session.execute(stock_sql, {"ids": list(owed)}):
        available = on_hand(m) - owed[m.id]
        target[m.id] = (
            available + Decimal(m.fallback_free_qty),
            available + Decimal(m.on_order_qty) + Decimal(m.fallback_expected_free_qty),
        )


async def push_for_lines(session: AsyncSession, lines: Iterable[OrderLine]) -> None:
    """Re-push every listing affected by a change in what these lines are owed. Fanned out by
    material, not just by product: a waiting order for one product lowers what can be made of
    every other product sharing its materials."""
    from app.services import kitting

    material_ids: set[int] = set()
    for line in lines:
        if line.needs_mapping or line.product_id is None:
            continue
        listing_push.enqueue_for_product(line.product_id, line.variant_id)
        if line.variant_id is None:
            result = await session.execute(
                select(ProductMaterial.material_id).where(ProductMaterial.product_id == line.product_id)
            )
            material_ids.update(result.scalars())
        else:
            bom = await buildability.get_resolved_variant_bom(session, line.product_id, line.variant_id)
            material_ids.update(b.material_id for b in bom)
        packaging = await kitting.get_resolved_kitting_bom(session, line.product_id, line.variant_id)
        material_ids.update(b.material_id for b in packaging)
    for material_id in material_ids:
        await listing_push.enqueue_for_material(session, material_id)
