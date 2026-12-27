from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import bindparam, delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.kitting import (
    DefaultKittingMaterial,
    OrderKittingAllocation,
    OrderKittingOverride,
    ProductKittingMaterial,
)
from app.models.listing import Listing, ListingPlatform
from app.models.material import Material, MaterialAdjustment
from app.models.order import Order, OrderFulfilmentMethod, OrderLine, OrderStatus
from app.models.variant import ProductVariant
from app.schemas.dashboard import OrderAwaitingPackaging
from app.schemas.kitting import OrderKittingOverrideLine, OrderKittingRequirementLine, OrderKittingSummary, VariantKittingBomLine
from app.services.costing import recompute_material
from app.services.material_categories import category_flag
from app.services.material_substitutes import FALLBACK_POOL_BY_MATERIAL_SQL, get_ranked_substitutes_by_material
from app.services.purchase_sql import ON_ORDER_BY_MATERIAL_SQL

# Packaging capacity counts each material's active fallbacks as stock of that material —
# see material_substitutes.FALLBACK_POOL_BY_MATERIAL_SQL. Unlike build capacity, the
# material-only figure isn't reported separately here: kitting capacity only ever reaches
# a caller through max_sellable and its "packaging" reason, and the per-line split lives
# on VariantKittingBomLine.
_KITTING_CAPACITY_BY_PRODUCT_SQL = text(
    f"""
    SELECT pkm.product_id,
           MIN(FLOOR((m.current_qty - m.allocated_qty + COALESCE(fb.fallback_free_qty, 0)) / pkm.qty_required))
               AS kitting_capacity
    FROM product_kitting_materials pkm
    JOIN materials m ON m.id = pkm.material_id
    LEFT JOIN ({FALLBACK_POOL_BY_MATERIAL_SQL}) fb ON fb.material_id = m.id
    GROUP BY pkm.product_id
    """
)

_KITTING_COST_PER_UNIT_BY_PRODUCT_SQL = text(
    """
    SELECT pkm.product_id, SUM(pkm.qty_required * m.avg_unit_cost) AS kitting_cost_per_unit
    FROM product_kitting_materials pkm
    JOIN materials m ON m.id = pkm.material_id
    GROUP BY pkm.product_id
    """
)

_EXPECTED_KITTING_CAPACITY_BY_PRODUCT_SQL = text(
    f"""
    SELECT pkm.product_id,
           MIN(FLOOR((m.current_qty - m.allocated_qty + COALESCE(oo.on_order_qty, 0)
                      + COALESCE(fb.fallback_expected_free_qty, 0)) / pkm.qty_required))
               AS expected_kitting_capacity
    FROM product_kitting_materials pkm
    JOIN materials m ON m.id = pkm.material_id
    LEFT JOIN ({ON_ORDER_BY_MATERIAL_SQL}) oo ON oo.material_id = m.id
    LEFT JOIN ({FALLBACK_POOL_BY_MATERIAL_SQL}) fb ON fb.material_id = m.id
    GROUP BY pkm.product_id
    """
)

# Per-material stock for the Python capacity paths below — the same inputs the two SQL
# aggregates above use, so a variant's capacity and its product's list-page capacity
# agree on what counts as available packaging.
_MATERIAL_STOCK_FOR_CAPACITY_SQL = text(
    f"""
    SELECT m.id, m.current_qty, m.allocated_qty, m.avg_unit_cost,
           COALESCE(oo.on_order_qty, 0) AS on_order_qty,
           COALESCE(fb.fallback_free_qty, 0) AS fallback_free_qty,
           COALESCE(fb.fallback_expected_free_qty, 0) AS fallback_expected_free_qty
    FROM materials m
    LEFT JOIN ({ON_ORDER_BY_MATERIAL_SQL}) oo ON oo.material_id = m.id
    LEFT JOIN ({FALLBACK_POOL_BY_MATERIAL_SQL}) fb ON fb.material_id = m.id
    WHERE m.id IN :ids
    """
).bindparams(bindparam("ids", expanding=True))

_RESOLVED_VARIANT_KITTING_BOM_SQL = text(
    """
    SELECT pkm.material_id, COALESCE(pvkm.qty_required, pkm.qty_required) AS effective_qty_required,
           CAST(NULL AS INTEGER) AS replaces_material_id
    FROM product_kitting_materials pkm
    LEFT JOIN product_variant_kitting_materials pvkm
        ON pvkm.variant_id = :variant_id AND pvkm.material_id = pkm.material_id AND pvkm.replaces_material_id IS NULL
    WHERE pkm.product_id = :product_id
      AND pkm.material_id NOT IN (
          SELECT replaces_material_id FROM product_variant_kitting_materials
          WHERE variant_id = :variant_id AND replaces_material_id IS NOT NULL
      )

    UNION ALL

    SELECT pvkm.material_id, pvkm.qty_required AS effective_qty_required, pvkm.replaces_material_id
    FROM product_variant_kitting_materials pvkm
    WHERE pvkm.variant_id = :variant_id
      AND (
          pvkm.replaces_material_id IS NOT NULL
          OR pvkm.material_id NOT IN (SELECT material_id FROM product_kitting_materials WHERE product_id = :product_id)
      )
    """
)


_RESOLVED_PRODUCT_VARIANTS_KITTING_BOM_SQL = text(
    """
    SELECT v.id AS variant_id, pkm.material_id,
           COALESCE(qo.qty_required, pkm.qty_required) AS effective_qty_required,
           CAST(NULL AS INTEGER) AS replaces_material_id
    FROM product_variants v
    CROSS JOIN product_kitting_materials pkm
    LEFT JOIN product_variant_kitting_materials qo
        ON qo.variant_id = v.id AND qo.material_id = pkm.material_id AND qo.replaces_material_id IS NULL
    LEFT JOIN product_variant_kitting_materials sub
        ON sub.variant_id = v.id AND sub.replaces_material_id = pkm.material_id
    WHERE v.product_id = :product_id AND pkm.product_id = :product_id AND sub.id IS NULL

    UNION ALL

    SELECT pvkm.variant_id, pvkm.material_id, pvkm.qty_required, pvkm.replaces_material_id
    FROM product_variant_kitting_materials pvkm
    JOIN product_variants v ON v.id = pvkm.variant_id
    WHERE v.product_id = :product_id
      AND (
          pvkm.replaces_material_id IS NOT NULL
          OR pvkm.material_id NOT IN (SELECT material_id FROM product_kitting_materials WHERE product_id = :product_id)
      )
    """
)


# Catalogue-wide analog of _RESOLVED_PRODUCT_VARIANTS_KITTING_BOM_SQL aggregated to a per-
# product cost range — the packaging twin of buildability._VARIANT_COST_RANGE_BY_PRODUCT_SQL,
# built the same way and for the same reason. See that constant for the full rationale.
_VARIANT_KITTING_COST_RANGE_BY_PRODUCT_SQL = text(
    """
    WITH resolved AS (
        SELECT v.product_id, v.id AS variant_id, pkm.material_id,
               COALESCE(qo.qty_required, pkm.qty_required) AS effective_qty_required
        FROM product_variants v
        JOIN product_kitting_materials pkm ON pkm.product_id = v.product_id
        LEFT JOIN product_variant_kitting_materials qo
            ON qo.variant_id = v.id AND qo.material_id = pkm.material_id AND qo.replaces_material_id IS NULL
        LEFT JOIN product_variant_kitting_materials sub
            ON sub.variant_id = v.id AND sub.replaces_material_id = pkm.material_id
        WHERE v.is_active = true AND sub.id IS NULL

        UNION ALL

        SELECT v.product_id, pvkm.variant_id, pvkm.material_id, pvkm.qty_required
        FROM product_variant_kitting_materials pvkm
        JOIN product_variants v ON v.id = pvkm.variant_id
        WHERE v.is_active = true
          AND (
              pvkm.replaces_material_id IS NOT NULL
              OR pvkm.material_id NOT IN (
                  SELECT material_id FROM product_kitting_materials WHERE product_id = v.product_id
              )
          )
    ),
    variant_cost AS (
        SELECT r.product_id, r.variant_id,
               SUM(r.effective_qty_required * m.avg_unit_cost) AS kitting_cost_per_unit
        FROM resolved r
        JOIN materials m ON m.id = r.material_id
        WHERE r.effective_qty_required > 0
        GROUP BY r.product_id, r.variant_id
    )
    SELECT product_id, MIN(kitting_cost_per_unit) AS cost_min, MAX(kitting_cost_per_unit) AS cost_max
    FROM variant_cost
    GROUP BY product_id
    """
)


async def get_default_kitting_bom(session: AsyncSession) -> list[DefaultKittingMaterial]:
    result = await session.execute(select(DefaultKittingMaterial))
    return list(result.scalars())


async def replace_default_kitting_bom(
    session: AsyncSession, lines: list[tuple[int, Decimal]]
) -> list[DefaultKittingMaterial]:
    await session.execute(delete(DefaultKittingMaterial))
    rows = [DefaultKittingMaterial(material_id=material_id, qty_required=qty_required) for material_id, qty_required in lines]
    session.add_all(rows)
    await session.commit()
    return await get_default_kitting_bom(session)


async def apply_default_kitting_bom(session: AsyncSession, product_id: int) -> None:
    """Seeds a newly-created product's kitting BOM from the user-configured default
    (Settings > General > Default kitting BOM) — a plain copy onto ProductKittingMaterial,
    not a live reference, so editing the default afterward never changes an
    already-created product's kitting BOM. A no-op when no default is configured.

    Deliberately never creates a Material — unlike the auto-created "4x6 Direct Thermal
    Label" this replaced, every line here already points at a real material the user
    picked and stocks themselves, so there's no risk of silently attaching an untracked,
    always-zero-stock ghost material to every new product."""
    defaults = await get_default_kitting_bom(session)
    for line in defaults:
        session.add(
            ProductKittingMaterial(product_id=product_id, material_id=line.material_id, qty_required=line.qty_required)
        )


async def get_resolved_kitting_bom(
    session: AsyncSession, product_id: int, variant_id: int | None
) -> list[VariantKittingBomLine]:
    """Resolves the effective kitting BOM for a product or one of its variants — same
    base+override resolution shape as buildability.get_resolved_variant_bom, but against
    the kitting tables, and (unlike that function) also handles variant_id=None directly
    so every caller (reconciliation, buildability, CRUD "effective view") can share one
    entry point instead of each branching on "no variant" themselves like builds.py does
    for the build BOM."""
    if variant_id is None:
        result = await session.execute(
            select(ProductKittingMaterial).where(ProductKittingMaterial.product_id == product_id)
        )
        return [
            VariantKittingBomLine(material_id=row.material_id, qty_required=Decimal(row.qty_required))
            for row in result.scalars()
        ]

    result = await session.execute(
        _RESOLVED_VARIANT_KITTING_BOM_SQL, {"product_id": product_id, "variant_id": variant_id}
    )
    return [
        VariantKittingBomLine(
            material_id=row.material_id,
            qty_required=Decimal(row.effective_qty_required),
            replaces_material_id=row.replaces_material_id,
        )
        for row in result
        if row.effective_qty_required > 0
    ]


async def get_kitting_capacity_by_product(session: AsyncSession) -> dict[int, int]:
    """Bulk (base-product-only, no variant resolution) free kitting capacity per product —
    the packaging analog of buildability.get_max_buildable_by_product. Products with no
    kitting BOM at all are simply absent from the result; the caller treats that as "no
    packaging constraint" rather than zero."""
    result = await session.execute(_KITTING_CAPACITY_BY_PRODUCT_SQL)
    return {row.product_id: int(row.kitting_capacity) for row in result}


async def get_expected_kitting_capacity_by_product(session: AsyncSession) -> dict[int, int]:
    result = await session.execute(_EXPECTED_KITTING_CAPACITY_BY_PRODUCT_SQL)
    return {row.product_id: int(row.expected_kitting_capacity) for row in result}


def combine_max_sellable(free_stock: int, kitting_capacity: int | None) -> tuple[int, str | None]:
    """free_stock is current_stock - allocated_qty; kitting_capacity is None when the
    product/variant has no kitting BOM at all, meaning packaging isn't a constraint.

    Returns (max_sellable, reason) — reason is "stock" or "packaging", whichever side of
    the min() actually won, so callers can explain why the number is what it is. Reason
    is None only when there's no kitting BOM at all: with nothing to compare free_stock
    against, there's no real constraint to name (max_sellable is just free_stock,
    unflagged, same as before this function reported a reason at all)."""
    if kitting_capacity is None:
        return free_stock, None
    if free_stock <= kitting_capacity:
        return free_stock, "stock"
    return kitting_capacity, "packaging"


def combine_expected_max_sellable(
    expected_max_buildable: int | None, expected_kitting_capacity: int | None
) -> tuple[int | None, str | None]:
    """Same shape as combine_max_sellable, but reason is "materials" or "packaging".
    If a kitting BOM exists but the product has no build BOM at all
    (expected_max_buildable is None), packaging is the only real number in play, so it's
    reported as the reason rather than None — unlike the no-kitting-BOM case, there IS a
    genuine constraint here, just nothing to compare it against."""
    if expected_kitting_capacity is None:
        return expected_max_buildable, None
    if expected_max_buildable is None:
        return expected_kitting_capacity, "packaging"
    if expected_max_buildable <= expected_kitting_capacity:
        return expected_max_buildable, "materials"
    return expected_kitting_capacity, "packaging"


def combine_theoretical_max_sellable(
    free_stock: int, max_buildable: int | None, kitting_capacity: int | None
) -> tuple[int, str | None]:
    """What could be sold right now if StockSmith builds to backfill an order rather than
    only selling already-assembled stock: free_stock (already built, unreserved) PLUS
    max_buildable (more buildable from raw materials already on hand — NOT counting
    on-order materials, unlike expected_max_buildable/combine_expected_max_sellable,
    since the premise here is "build from what's actually in the building right now",
    not "eventually, once a purchase order lands"). Still capped by on-hand packaging
    capacity (kitting_capacity, not expected_kitting_capacity, for the same reason) —
    reason is "stock"/"materials" vs "packaging", mirroring combine_max_sellable's/
    combine_expected_max_sellable's vocabulary. Only used when a product's
    push_buildable_capacity flag is on (see listing_push._resolve_max_sellable); when
    it's off, combine_max_sellable's real, already-built-only figure is used instead."""
    capacity = free_stock + (max_buildable or 0)
    if kitting_capacity is None:
        return capacity, None
    if capacity <= kitting_capacity:
        return capacity, "materials"
    return kitting_capacity, "packaging"


def _fill_line_capacity(line: VariantKittingBomLine, m: object) -> None:
    """Attaches one resolved kitting line's own bottleneck, from a
    _MATERIAL_STOCK_FOR_CAPACITY_SQL row: free on-hand stock now vs. eventually (counting
    on-order), once from the material's own shelf (line_max_buildable) and once pooled
    with its active fallbacks (line_max_buildable_incl_fallbacks — see
    material_substitutes.FALLBACK_POOL_BY_MATERIAL_SQL). Capacity is the pooled figure;
    the own-shelf one is what the shortage suggestions key off."""
    free = Decimal(m.current_qty) - Decimal(m.allocated_qty)
    expected_free = free + Decimal(m.on_order_qty)
    line.line_max_buildable = int(free // line.qty_required)
    line.line_expected_max_buildable = int(expected_free // line.qty_required)
    line.line_max_buildable_incl_fallbacks = int((free + Decimal(m.fallback_free_qty)) // line.qty_required)
    line.line_expected_max_buildable_incl_fallbacks = int(
        (expected_free + Decimal(m.fallback_expected_free_qty)) // line.qty_required
    )
    line.unit_cost = Decimal(m.avg_unit_cost)


async def _attach_kitting_suggestions(session: AsyncSession, boms: list[list[VariantKittingBomLine]]) -> None:
    """Same rule as buildability.compute_variant_buildability: a line whose OWN shelf can't
    pack a single unit is a shortfall a person has to resolve, so its ranked fallbacks are
    offered on the line — even when a fallback is already carrying the capacity figure,
    because someone still has to choose which one to reach for at pack time."""
    short_material_ids = {line.material_id for bom in boms for line in bom if line.line_max_buildable == 0}
    if not short_material_ids:
        return
    substitutes_by_material = await get_ranked_substitutes_by_material(session, short_material_ids)
    for bom in boms:
        for line in bom:
            if line.material_id in short_material_ids:
                line.suggested_substitutes = substitutes_by_material.get(line.material_id, [])


def _kitting_capacity(bom: list[VariantKittingBomLine]) -> tuple[int, int]:
    return (
        min(line.line_max_buildable_incl_fallbacks for line in bom),
        min(line.line_expected_max_buildable_incl_fallbacks for line in bom),
    )


async def compute_variant_kitting_capacity(
    session: AsyncSession, product_id: int, variant_id: int | None
) -> tuple[int | None, int | None, list[VariantKittingBomLine]]:
    """Per-variant (or bare-product, when variant_id is None) analog of
    buildability.compute_variant_buildability, but for packaging: how many MORE units
    could be packed right now from free on-hand packaging (kitting_capacity) vs
    eventually, counting on-order packaging too (expected_kitting_capacity). Returns
    (None, None, []) when there's no kitting BOM at all — packaging isn't tracked for
    this product/variant, so it should never be treated as a zero-capacity constraint."""
    bom = await get_resolved_kitting_bom(session, product_id, variant_id)
    if not bom:
        return None, None, bom

    material_ids = [line.material_id for line in bom]
    rows = await session.execute(_MATERIAL_STOCK_FOR_CAPACITY_SQL, {"ids": material_ids})
    materials = {row.id: row for row in rows}

    for line in bom:
        _fill_line_capacity(line, materials[line.material_id])
    await _attach_kitting_suggestions(session, [bom])

    kitting_capacity, expected_kitting_capacity = _kitting_capacity(bom)
    return kitting_capacity, expected_kitting_capacity, bom


async def compute_variant_kitting_cost_per_unit(
    session: AsyncSession, product_id: int, variant_id: int | None
) -> Decimal | None:
    """Packaging-cost analog of buildability.compute_variant_buildability's cost calc —
    SUM(qty_required * avg_unit_cost) over the resolved kitting BOM. Reuses
    get_resolved_kitting_bom, which already handles variant_id=None for a bare product,
    so unlike the build-BOM equivalent this needs no separate bare-product code path.
    Returns None when there's no kitting BOM at all (nothing to cost)."""
    bom = await get_resolved_kitting_bom(session, product_id, variant_id)
    if not bom:
        return None

    material_ids = [line.material_id for line in bom]
    rows = await session.execute(
        text("SELECT id, avg_unit_cost FROM materials WHERE id IN :ids").bindparams(
            bindparam("ids", expanding=True)
        ),
        {"ids": material_ids},
    )
    cost_by_id = {row.id: Decimal(row.avg_unit_cost) for row in rows}
    return sum((cost_by_id[line.material_id] * line.qty_required for line in bom), start=Decimal(0))


def kitting_cost_per_unit_from_bom(bom: list[VariantKittingBomLine]) -> Decimal | None:
    """SUM(qty_required * unit_cost) over an already-resolved, already-costed kitting BOM —
    the zero-extra-query form of compute_variant_kitting_cost_per_unit, for callers that
    already hold a BOM back from compute_variant_kitting_capacity or its bulk sibling (the
    only two paths that populate unit_cost).

    None when there's no kitting BOM, matching compute_variant_kitting_cost_per_unit, so
    "this product has no packaging" stays distinguishable from "its packaging is free"."""
    if not bom:
        return None
    return sum((line.qty_required * (line.unit_cost or Decimal(0)) for line in bom), start=Decimal(0))


async def get_kitting_cost_per_unit_by_product(session: AsyncSession) -> dict[int, Decimal]:
    """Bulk base-product kitting cost per unit, one query for the whole catalog — the
    packaging analog of buildability.get_cost_per_unit_by_product, and the same shape as
    get_kitting_capacity_by_product beside it. Base BOM only: variant overrides are resolved
    per variant by the capacity paths, which carry their own unit costs."""
    rows = await session.execute(_KITTING_COST_PER_UNIT_BY_PRODUCT_SQL)
    return {row.product_id: Decimal(row.kitting_cost_per_unit) for row in rows if row.kitting_cost_per_unit is not None}


async def get_kitting_cost_per_unit_range_by_product(session: AsyncSession) -> dict[int, tuple[Decimal, Decimal]]:
    """(lowest, highest) packaging cost across a product's ACTIVE variants, catalogue-wide in
    one query — the packaging analog of buildability.get_cost_per_unit_range_by_product, and
    the variant-aware companion to get_kitting_cost_per_unit_by_product above."""
    rows = await session.execute(_VARIANT_KITTING_COST_RANGE_BY_PRODUCT_SQL)
    return {
        row.product_id: (Decimal(str(row.cost_min)), Decimal(str(row.cost_max)))
        for row in rows
        if row.cost_min is not None
    }


def _clamp_value_to_ceiling(
    value: int | None, reason: str | None, platform_ceiling_qty: int | None
) -> tuple[int | None, str | None]:
    if value is not None and platform_ceiling_qty is not None and platform_ceiling_qty < value:
        return platform_ceiling_qty, "ceiling"
    return value, reason


def apply_platform_ceiling(
    max_sellable: int,
    max_sellable_reason: str | None,
    expected_max_sellable: int | None,
    expected_max_sellable_reason: str | None,
    platform_ceiling_qty: int | None,
) -> tuple[int, str | None, int | None, str | None]:
    """Final clamp on top of the stock/packaging combination: a manual, product-level
    cap (Product.platform_ceiling_qty) applied uniformly to every variant's own numbers,
    with its own "ceiling" reason — but only when it's actually the tightest constraint
    (a variant already below the cap is untouched). Shared by compute_max_sellable (the
    per-variant path) and _read_product's bulk dict-based path, which combines the same
    way but without a kitting BOM to resolve."""
    max_sellable, max_sellable_reason = _clamp_value_to_ceiling(max_sellable, max_sellable_reason, platform_ceiling_qty)
    expected_max_sellable, expected_max_sellable_reason = _clamp_value_to_ceiling(
        expected_max_sellable, expected_max_sellable_reason, platform_ceiling_qty
    )
    return max_sellable, max_sellable_reason, expected_max_sellable, expected_max_sellable_reason


async def compute_max_sellable(
    session: AsyncSession,
    product_id: int,
    variant_id: int | None,
    current_stock: int,
    allocated_qty: int,
    expected_max_buildable: int | None,
    platform_ceiling_qty: int | None = None,
    max_buildable: int | None = None,
) -> tuple[int, str | None, int | None, str | None, int, str | None, list[VariantKittingBomLine]]:
    """Combines free finished-goods stock (current_stock - allocated_qty) with free
    packaging capacity to answer "how many could ship right now" (max_sellable),
    "...eventually, counting on-order supply of both raw materials and packaging"
    (expected_max_sellable), and "...right now, if StockSmith builds to backfill an
    order using only materials already on hand" (theoretical_max_sellable) — plus each's
    binding reason, so callers can explain a low number as "nothing built", "out of
    packaging", or "out of raw materials too". Also returns the resolved kitting BOM,
    each line carrying its own bottleneck, for display alongside the build BOM's
    equivalent. See apply_platform_ceiling for the manual-cap clamp applied here."""
    kitting_capacity, expected_kitting_capacity, kitting_bom = await compute_variant_kitting_capacity(
        session, product_id, variant_id
    )
    from app.services import buildability, demand  # demand imports this module

    owed = await demand.load(session)
    free_stock = owed.free_stock(product_id, variant_id, current_stock - allocated_qty)
    kitting_capacity, expected_kitting_capacity = owed.cap_packaging(
        demand.bom_quantities(kitting_bom), kitting_capacity, expected_kitting_capacity
    )
    if owed.build_materials:
        if variant_id is None:
            build_bom = owed.base_boms.get(product_id, {})
        else:
            build_bom = demand.bom_quantities(
                await buildability.get_resolved_variant_bom(session, product_id, variant_id)
            )
        max_buildable, expected_max_buildable = owed.cap_buildable(build_bom, max_buildable, expected_max_buildable)
    max_sellable, max_sellable_reason = combine_max_sellable(free_stock, kitting_capacity)
    expected_max_sellable, expected_max_sellable_reason = combine_expected_max_sellable(
        expected_max_buildable, expected_kitting_capacity
    )
    theoretical_max_sellable, theoretical_max_sellable_reason = combine_theoretical_max_sellable(
        free_stock, max_buildable, kitting_capacity
    )
    max_sellable, max_sellable_reason, expected_max_sellable, expected_max_sellable_reason = apply_platform_ceiling(
        max_sellable, max_sellable_reason, expected_max_sellable, expected_max_sellable_reason, platform_ceiling_qty
    )
    theoretical_max_sellable, theoretical_max_sellable_reason = _clamp_value_to_ceiling(
        theoretical_max_sellable, theoretical_max_sellable_reason, platform_ceiling_qty
    )
    return (
        max_sellable,
        max_sellable_reason,
        expected_max_sellable,
        expected_max_sellable_reason,
        theoretical_max_sellable,
        theoretical_max_sellable_reason,
        kitting_bom,
    )


async def get_resolved_kitting_boms_by_variant(
    session: AsyncSession, product_id: int
) -> dict[int, list[VariantKittingBomLine]]:
    """Bulk analog of get_resolved_kitting_bom(variant_id=<each variant>) — resolves
    every variant's effective kitting BOM in one query instead of one query per variant.
    A variant with no kitting BOM at all is simply absent from the returned dict."""
    result = await session.execute(_RESOLVED_PRODUCT_VARIANTS_KITTING_BOM_SQL, {"product_id": product_id})
    boms: dict[int, list[VariantKittingBomLine]] = {}
    for row in result:
        if row.effective_qty_required <= 0:
            continue
        boms.setdefault(row.variant_id, []).append(
            VariantKittingBomLine(
                material_id=row.material_id,
                qty_required=Decimal(row.effective_qty_required),
                replaces_material_id=row.replaces_material_id,
            )
        )
    return boms


async def compute_variants_kitting_capacity_bulk(
    session: AsyncSession, product_id: int, variant_ids: list[int]
) -> dict[int, tuple[int | None, int | None, list[VariantKittingBomLine]]]:
    """Bulk analog of compute_variant_kitting_capacity for every variant_id given (all
    must belong to product_id). 2 queries total regardless of len(variant_ids)."""
    boms_by_variant = await get_resolved_kitting_boms_by_variant(session, product_id)

    all_material_ids = {line.material_id for bom in boms_by_variant.values() for line in bom}
    materials: dict[int, object] = {}
    if all_material_ids:
        rows = await session.execute(_MATERIAL_STOCK_FOR_CAPACITY_SQL, {"ids": list(all_material_ids)})
        materials = {row.id: row for row in rows}

    results: dict[int, tuple[int | None, int | None, list[VariantKittingBomLine]]] = {}
    for variant_id in variant_ids:
        bom = boms_by_variant.get(variant_id, [])
        if not bom:
            results[variant_id] = (None, None, bom)
            continue
        for line in bom:
            _fill_line_capacity(line, materials[line.material_id])
        kitting_capacity, expected_kitting_capacity = _kitting_capacity(bom)
        results[variant_id] = (kitting_capacity, expected_kitting_capacity, bom)
    await _attach_kitting_suggestions(session, [bom for _, _, bom in results.values()])
    return results


async def compute_max_sellable_bulk(
    session: AsyncSession,
    product_id: int,
    variants: list[ProductVariant],
    expected_max_buildable_by_variant: dict[int, int | None],
    platform_ceiling_qty: int | None,
    max_buildable_by_variant: dict[int, int | None] | None = None,
) -> dict[int, tuple[int, str | None, int | None, str | None, int, str | None, list[VariantKittingBomLine]]]:
    """Bulk analog of compute_max_sellable for every variant in `variants` (ProductVariant
    ORM rows, all belonging to product_id). Reuses the existing pure helpers
    (combine_max_sellable, combine_expected_max_sellable, combine_theoretical_max_sellable,
    apply_platform_ceiling) unchanged — only the DB-backed kitting-capacity lookup needed
    batching."""
    max_buildable_by_variant = max_buildable_by_variant or {}
    kitting = await compute_variants_kitting_capacity_bulk(session, product_id, [v.id for v in variants])
    from app.services import buildability, demand  # demand imports this module

    owed = await demand.load(session)
    build_boms = (
        await buildability.get_resolved_variant_boms_by_variant(session, product_id) if owed.build_materials else {}
    )
    results: dict[int, tuple[int, str | None, int | None, str | None, int, str | None, list[VariantKittingBomLine]]] = {}
    for v in variants:
        kitting_capacity, expected_kitting_capacity, kitting_bom = kitting.get(v.id, (None, None, []))
        free_stock = owed.free_stock(product_id, v.id, v.current_stock - v.allocated_qty)
        kitting_capacity, expected_kitting_capacity = owed.cap_packaging(
            demand.bom_quantities(kitting_bom), kitting_capacity, expected_kitting_capacity
        )
        max_buildable, expected_max_buildable = owed.cap_buildable(
            demand.bom_quantities(build_boms.get(v.id, [])),
            max_buildable_by_variant.get(v.id),
            expected_max_buildable_by_variant.get(v.id),
        )
        max_sellable, max_sellable_reason = combine_max_sellable(free_stock, kitting_capacity)
        expected_max_sellable, expected_max_sellable_reason = combine_expected_max_sellable(
            expected_max_buildable, expected_kitting_capacity
        )
        theoretical_max_sellable, theoretical_max_sellable_reason = combine_theoretical_max_sellable(
            free_stock, max_buildable, kitting_capacity
        )
        max_sellable, max_sellable_reason, expected_max_sellable, expected_max_sellable_reason = apply_platform_ceiling(
            max_sellable, max_sellable_reason, expected_max_sellable, expected_max_sellable_reason, platform_ceiling_qty
        )
        theoretical_max_sellable, theoretical_max_sellable_reason = _clamp_value_to_ceiling(
            theoretical_max_sellable, theoretical_max_sellable_reason, platform_ceiling_qty
        )
        results[v.id] = (
            max_sellable,
            max_sellable_reason,
            expected_max_sellable,
            expected_max_sellable_reason,
            theoretical_max_sellable,
            theoretical_max_sellable_reason,
            kitting_bom,
        )
    return results


async def _compute_auto_kitting_totals(
    session: AsyncSession, lines: list[OrderLine], line_qty: Callable[[OrderLine], int]
) -> dict[int, Decimal]:
    """Sums each line's resolved kitting BOM x line_qty(line) by material — the
    pre-override "default" requirement, before any OrderKittingOverride is applied."""
    auto: dict[int, Decimal] = {}
    for line in lines:
        if line.needs_mapping or line.product_id is None:
            continue
        qty = line_qty(line)
        if qty <= 0:
            continue
        bom = await get_resolved_kitting_bom(session, line.product_id, line.variant_id)
        for bom_line in bom:
            auto[bom_line.material_id] = auto.get(bom_line.material_id, Decimal(0)) + bom_line.qty_required * qty
    return auto


def _apply_kitting_overrides(
    auto: dict[int, Decimal], overrides: list[OrderKittingOverride]
) -> dict[int, Decimal]:
    """Same 3-kind semantics as a variant BOM override (qty override / substitution /
    additive), except here qty_required is an absolute total for the whole order rather
    than a per-unit rate, since an order isn't "built" repeatedly the way a product is."""
    replaced_material_ids = {o.replaces_material_id for o in overrides if o.replaces_material_id is not None}
    result = {material_id: qty for material_id, qty in auto.items() if material_id not in replaced_material_ids}
    for o in overrides:
        result[o.material_id] = Decimal(o.qty_required)
    return {material_id: qty for material_id, qty in result.items() if qty > 0}


async def auto_apply_multiunit_kitting_override(session: AsyncSession, order: Order) -> None:
    """One-box-either-way default: once an order's units add up to more than one — whether
    that's several lines or a single line with qty>1 — packaging-category kitting
    materials (box, label, tape) are assumed to ship once for the whole order rather than
    scaling per unit. Which categories those are is configurable — the auto_kitting_per_order
    flag on the category row, seeded to packaging alone. Auto-inserts an OrderKittingOverride(qty=1) for each such material
    the first time it appears on the order with no override row yet.

    Deliberately insert-only, keyed on "no existing override for this material" rather
    than re-asserting qty=1 every call: a user who's manually raised it (a genuinely
    multi-box order) must never have that overwritten by a later re-allocation or a
    second sync adding more lines to the same order. Kitting materials whose category
    doesn't carry the flag are left alone entirely, still scaling with qty as normal."""
    lines = list((await session.execute(select(OrderLine).where(OrderLine.order_id == order.id))).scalars())
    total_qty = sum(l.ordered_qty for l in lines if not l.needs_mapping and l.product_id is not None)
    if total_qty <= 1:
        return

    auto = await _compute_auto_kitting_totals(session, lines, lambda l: l.ordered_qty)
    if not auto:
        return

    materials = {
        m.id: m
        for m in (await session.execute(select(Material).where(Material.id.in_(auto)))).scalars()
    }
    existing_material_ids = set(
        (
            await session.execute(
                select(OrderKittingOverride.material_id).where(OrderKittingOverride.order_id == order.id)
            )
        ).scalars()
    )
    for material_id in auto:
        material = materials.get(material_id)
        if material is None or not category_flag(material, "auto_kitting_per_order"):
            continue
        if material_id in existing_material_ids:
            continue
        session.add(OrderKittingOverride(order_id=order.id, material_id=material_id, qty_required=1))


async def _compute_kitting_requirement(
    session: AsyncSession, order_id: int, lines: list[OrderLine], line_qty: Callable[[OrderLine], int]
) -> dict[int, Decimal]:
    # Overrides are absolute totals for the whole order, so they only make sense while
    # the order has any activity under this keying (any line with qty > 0). Without this
    # gate, a fully-shipped or fully-cancelled order's reservation target would still
    # include the override qty forever — a phantom reservation that never releases.
    has_activity = any(
        not l.needs_mapping and l.product_id is not None and line_qty(l) > 0 for l in lines
    )
    if not has_activity:
        return {}

    auto = await _compute_auto_kitting_totals(session, lines, line_qty)
    overrides = list(
        (await session.execute(select(OrderKittingOverride).where(OrderKittingOverride.order_id == order_id)))
        .scalars()
    )
    return _apply_kitting_overrides(auto, overrides)


async def reconcile_order_kitting(session: AsyncSession, order: Order) -> None:
    """Recomputes the order's current kitting reservation/consumption targets and diffs
    them against the OrderKittingAllocation ledger, applying only the delta. Called after
    any allocate/ship/cancel/deallocate on the order, or after its kitting overrides
    change — safe to call repeatedly and idempotent given unchanged inputs.

    Reservation target is keyed on each line's allocated-but-not-yet-shipped qty (so it
    naturally drops as shipping consumes it). Consumption target is keyed on shipped_qty
    (monotonic, mirrors how current_stock only ever decrements at ship time for products)
    — consume_delta is only ever nonzero right after a ship, since nothing else changes
    shipped_qty, so the raise below can only trigger from the ship path.

    Also freezes each material's unit cost onto the ledger the first time it's consumed,
    which is what makes this ledger the order's complete kitting-COGS record — see
    get_kitting_cogs_by_order.

    Reservation shortfalls (at allocate/cancel/deallocate time) never block or raise — a
    grant is simply partial, same as _allocate_line's product stock grant; see
    get_orders_awaiting_packaging for how that shortfall is surfaced instead. Consumption
    shortfalls (at ship time) DO raise — mirrors ship_line's own "No allocated units to
    ship" failure semantics: shipping already enforces physical reality strictly for
    product stock, so a genuinely-missing packaging material fails the same way rather
    than silently under-consuming and leaving the reservation ledger inconsistent.
    """
    lines = list((await session.execute(select(OrderLine).where(OrderLine.order_id == order.id))).scalars())

    reserved_target = await _compute_kitting_requirement(
        session, order.id, lines, lambda l: l.allocated_qty - l.shipped_qty
    )
    # short_shipped_qty is added back: a unit corrected off the original shipment
    # (allocation.correct_shipped_qty) still went out in a parcel whose packaging was
    # consumed, so the correction must not read as packaging to un-consume.
    consumed_target = await _compute_kitting_requirement(
        session, order.id, lines, lambda l: l.shipped_qty + l.short_shipped_qty
    )

    ledger_rows = {
        row.material_id: row
        for row in (
            await session.execute(select(OrderKittingAllocation).where(OrderKittingAllocation.order_id == order.id))
        ).scalars()
    }

    material_ids = set(reserved_target) | set(consumed_target) | set(ledger_rows)
    for material_id in material_ids:
        ledger = ledger_rows.get(material_id)
        current_reserved = Decimal(ledger.reserved_qty) if ledger else Decimal(0)
        current_consumed = Decimal(ledger.consumed_qty) if ledger else Decimal(0)
        # Seeded from the existing row and only ever assigned when still None (below), so a
        # second partial ship never re-freezes an already-frozen cost at a newer price, and
        # a reservation-only pass leaves it NULL.
        consumed_unit_cost = (
            Decimal(ledger.unit_cost_snapshot)
            if ledger is not None and ledger.unit_cost_snapshot is not None
            else None
        )
        target_reserved = reserved_target.get(material_id, Decimal(0))
        target_consumed = consumed_target.get(material_id, Decimal(0))

        material = await session.get(Material, material_id)
        if material is None:
            continue

        # Consumption only ever grows (shipped_qty is monotonic) — physically decrements
        # current_qty via the same MaterialAdjustment + recompute pattern builds.py uses.
        # Release the matching reservation first, in the same in-memory object, so the
        # flush inside recompute_material sees allocated_qty already reduced alongside
        # the new (lower) current_qty — otherwise the two could transiently violate
        # ck_materials_allocated_qty_range before both changes land together.
        consume_delta = target_consumed - current_consumed
        if consume_delta > 0:
            release = min(consume_delta, current_reserved)
            # Post-consumption, current_qty must still cover every OTHER order's
            # outstanding reservation (ck_materials_allocated_qty_range). This order's
            # own reservation is released below, so the bound is:
            #   consume_delta <= current_qty - allocated_qty + release
            # When this order was fully reserved (release == consume_delta) this always
            # holds; it only bites when shipping more than was reserved (a partial grant
            # under shortage) and the unreserved remainder doesn't fit in free stock.
            available = Decimal(material.current_qty) - Decimal(material.allocated_qty) + release
            if consume_delta > available:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Cannot ship: insufficient packaging material '{material.name}' "
                        f"(need {consume_delta}, only {available} on hand and not reserved by other orders)"
                    ),
                )
            material.allocated_qty = max(Decimal(0), Decimal(material.allocated_qty) - release)
            current_reserved -= release

            # Freeze what this packaging actually cost, at the moment it's first consumed —
            # the kitting analog of Order.shipping_cost_snapshot. Read before the adjustment
            # purely for clarity: costing.recompute_material derives avg_unit_cost from
            # purchases alone, so a negative adjustment can't move it either way.
            if consumed_unit_cost is None:
                consumed_unit_cost = Decimal(material.avg_unit_cost)

            session.add(
                MaterialAdjustment(
                    material_id=material_id,
                    qty_delta=-consume_delta,
                    reason=f"Order #{order.id} shipped (kitting)",
                    order_id=order.id,
                )
            )
            material = await recompute_material(session, material_id)
            current_consumed += consume_delta

        # Reservation: grant capped by free capacity (partial grant, never blocks/raises —
        # see docstring), or release down to the new (possibly ship-reduced) target.
        reserve_delta = target_reserved - current_reserved
        if reserve_delta > 0:
            free = Decimal(material.current_qty) - Decimal(material.allocated_qty)
            grant = max(Decimal(0), min(reserve_delta, free))
            material.allocated_qty = Decimal(material.allocated_qty) + grant
            current_reserved += grant
        elif reserve_delta < 0:
            release = min(-reserve_delta, current_reserved)
            material.allocated_qty = Decimal(material.allocated_qty) - release
            current_reserved -= release

        if consume_delta != 0 or reserve_delta != 0:
            # Packaging capacity for every OTHER product/variant sharing this material
            # depends on current_qty - allocated_qty (see compute_variant_kitting_
            # capacity) — a reservation change alone (not just consumption) can shift
            # that. Deferred import: avoids a module-load-time cycle (listing_push pulls
            # in kitting.py itself for compute_max_sellable).
            from app.services import listing_push

            await listing_push.enqueue_for_material(session, material_id)

        if ledger is None:
            session.add(
                OrderKittingAllocation(
                    order_id=order.id,
                    material_id=material_id,
                    reserved_qty=current_reserved,
                    consumed_qty=current_consumed,
                    unit_cost_snapshot=consumed_unit_cost,
                )
            )
        else:
            ledger.reserved_qty = current_reserved
            ledger.consumed_qty = current_consumed
            ledger.unit_cost_snapshot = consumed_unit_cost


_KITTING_COGS_ROWS_SQL = text(
    """
    SELECT oka.order_id,
           oka.consumed_qty,
           COALESCE(oka.unit_cost_snapshot, m.avg_unit_cost) AS unit_cost
    FROM order_kitting_allocations oka
    JOIN materials m ON m.id = oka.material_id
    WHERE oka.order_id IN :ids AND oka.consumed_qty > 0
    """
).bindparams(bindparam("ids", expanding=True))


async def get_kitting_cogs_by_order(session: AsyncSession, order_ids: Sequence[int]) -> dict[int, Decimal]:
    """Realised (shipped-basis) packaging cost per order, in one query no matter how many
    orders are asked for — list_orders pages up to 200 at a time, so a per-order recompute
    of _compute_kitting_requirement is not an option on that path.

    Reads the OrderKittingAllocation ledger rather than recomputing
    _compute_kitting_requirement(..., lambda l: l.shipped_qty): the ledger IS that target,
    materialised by reconcile_order_kitting at ship time, and it's the more truthful of the
    two. Consumption is monotonic (reconcile only ever applies a positive consume_delta), so
    lowering an override after the order shipped leaves the recomputed target below what
    physically left the building while consumed_qty stays right.

    unit_cost_snapshot is the cost frozen at first consumption; it's NULL on rows written
    before that column existed, which fall back to the material's live avg_unit_cost.

    An order with no consumption is absent from the result rather than present with a zero —
    callers decide whether that reads as "nothing shipped yet" or "no packaging"; both
    contribute nothing to COGS.

    The rows are summed here rather than by SQL's SUM(). On SQLite these columns come back
    as floats, so SUM() accumulates binary error that no amount of post-hoc conversion can
    undo: order 20 on real data summed a 0.552442 box and a 0.01099 label to
    0.5634319999999999, and that figure reached net_profit and disagreed with the same
    total computed by get_order_kitting_summary, which has always used Decimal. Converting
    each factor separately keeps both paths exact and identical by construction. Still one
    query — it returns a handful of rows per order instead of one, which is nothing next to
    the round trip."""
    if not order_ids:
        return {}
    rows = await session.execute(_KITTING_COGS_ROWS_SQL, {"ids": list(order_ids)})
    totals: dict[int, Decimal] = {}
    for row in rows:
        # str() first: Decimal(float) would expand the full binary representation.
        cost = Decimal(str(row.consumed_qty)) * Decimal(str(row.unit_cost))
        totals[row.order_id] = totals.get(row.order_id, Decimal(0)) + cost
    return totals


async def get_order_kitting_summary(session: AsyncSession, order_id: int) -> OrderKittingSummary:
    """Read-only view for the order-level kitting override editor: the default
    (pre-override) requirement per material based on each line's full ordered_qty (not
    just what's currently allocated/shipped — this is a forward-looking "what will this
    order need" view, independent of allocation state), the effective requirement after
    overrides, current saved overrides, and the ledger's actual reserved/consumed qty for
    transparency.

    Costs come in both bases, deliberately. effective_cost is forward-looking (ordered
    basis) so the editor's Cost column sits consistently beside auto_qty/effective_qty and
    moves the moment an override is saved — that's the number the user is steering.
    consumed_cost is realised (shipped basis) and consumed_cost_total is exactly what
    OrderRead.kitting_cogs reports, exposed here so the UI can show both without a second
    round-trip. They converge once the order has fully shipped.

    unit_cost is the cost frozen at first consumption where there is one (unit_cost_is_frozen
    says which), else the material's live avg_unit_cost — matching how
    get_kitting_cogs_by_order values the same rows."""
    lines = list((await session.execute(select(OrderLine).where(OrderLine.order_id == order_id))).scalars())
    auto = await _compute_auto_kitting_totals(session, lines, lambda l: l.ordered_qty)

    overrides = list(
        (await session.execute(select(OrderKittingOverride).where(OrderKittingOverride.order_id == order_id)))
        .scalars()
    )
    effective = _apply_kitting_overrides(auto, overrides)

    ledger_rows = {
        row.material_id: row
        for row in (
            await session.execute(select(OrderKittingAllocation).where(OrderKittingAllocation.order_id == order_id))
        ).scalars()
    }

    material_ids = set(auto) | set(effective) | set(ledger_rows)
    materials = {
        m.id: m
        for m in (
            await session.execute(select(Material).where(Material.id.in_(material_ids)))
        ).scalars()
    } if material_ids else {}

    result_lines = []
    for material_id in material_ids:
        ledger = ledger_rows.get(material_id)
        material = materials.get(material_id)
        frozen = ledger.unit_cost_snapshot if ledger is not None else None
        if frozen is not None:
            unit_cost = Decimal(frozen)
        elif material is not None:
            unit_cost = Decimal(material.avg_unit_cost)
        else:
            unit_cost = Decimal(0)
        consumed_qty = Decimal(ledger.consumed_qty) if ledger is not None else Decimal(0)
        # Floor the forward-looking requirement at what's already been consumed. Consumption
        # is monotonic (see get_kitting_cogs_by_order), so lowering or removing an override
        # after the order shipped — or an additive override that now sits at 0 — leaves the
        # recomputed effective total below what physically left the building for this order.
        # Without this, such a line reports effective_qty 0 while consumed_qty stays 1, and
        # effective_cost_total silently drops it, breaking the "effective and consumed
        # converge once fully shipped" invariant the editor promises.
        effective_qty = max(effective.get(material_id, Decimal(0)), consumed_qty)
        result_lines.append(
            OrderKittingRequirementLine(
                material_id=material_id,
                material_name=material.name if material is not None else "Unknown material",
                auto_qty=auto.get(material_id, Decimal(0)),
                effective_qty=effective_qty,
                reserved_qty=Decimal(ledger.reserved_qty) if ledger is not None else Decimal(0),
                consumed_qty=consumed_qty,
                unit_cost=unit_cost,
                unit_cost_is_frozen=frozen is not None,
                effective_cost=effective_qty * unit_cost,
                consumed_cost=consumed_qty * unit_cost,
            )
        )
    result_lines.sort(key=lambda l: l.material_name)

    override_lines = [
        OrderKittingOverrideLine(
            material_id=o.material_id, qty_required=Decimal(o.qty_required), replaces_material_id=o.replaces_material_id
        )
        for o in overrides
    ]

    return OrderKittingSummary(
        overrides=override_lines,
        lines=result_lines,
        effective_cost_total=sum((l.effective_cost for l in result_lines), start=Decimal(0)),
        consumed_cost_total=sum((l.consumed_cost for l in result_lines), start=Decimal(0)),
    )


async def sync_listing_ceiling_qty(
    session: AsyncSession, product_id: int, variant_id: int | None, ceiling_qty: int | None
) -> None:
    """Writes expected_max_sellable into Listing.ceiling_qty/last_synced_qty/
    last_synced_at — columns already reserved in the schema for exactly this ("the
    future quantity-push phase... not implemented yet"). Local bookkeeping only, no
    outbound call to Etsy; a no-op if this product/variant has no Etsy listing on record."""
    if ceiling_qty is None:
        return
    result = await session.execute(
        select(Listing).where(
            Listing.product_id == product_id,
            Listing.variant_id == variant_id,
            Listing.platform == ListingPlatform.etsy,
        )
    )
    now = datetime.now(timezone.utc)
    # Every listing sharing the unit's SKU draws on the same stock, so each gets the figure.
    for listing in result.scalars():
        listing.ceiling_qty = ceiling_qty
        listing.last_synced_qty = ceiling_qty
        listing.last_synced_at = now


async def get_orders_awaiting_packaging(session: AsyncSession) -> list[OrderAwaitingPackaging]:
    """Orders whose kitting reservation was only partially granted due to insufficient
    packaging material — the packaging analog of buildability.get_orders_awaiting_inventory.
    Recomputed live rather than read off the ledger, since OrderKittingAllocation only
    stores what was actually granted, not the target it may have fallen short of."""
    orders = list(
        (
            await session.execute(
                select(Order).where(
                    Order.status.in_([OrderStatus.pending, OrderStatus.allocated]),
                    # Already shipped on the marketplace: nothing left to pack, so not "awaiting".
                    Order.marketplace_shipped_at.is_(None),
                )
            )
        ).scalars()
    )
    if not orders:
        return []

    order_ids = [o.id for o in orders]
    lines_by_order: dict[int, list[OrderLine]] = {}
    for line in (await session.execute(select(OrderLine).where(OrderLine.order_id.in_(order_ids)))).scalars():
        lines_by_order.setdefault(line.order_id, []).append(line)

    ledger_by_order: dict[int, dict[int, OrderKittingAllocation]] = {}
    for row in (
        await session.execute(select(OrderKittingAllocation).where(OrderKittingAllocation.order_id.in_(order_ids)))
    ).scalars():
        ledger_by_order.setdefault(row.order_id, {})[row.material_id] = row

    shortfalls: list[tuple[Order, int, Decimal]] = []
    material_ids_needed: set[int] = set()
    for order in orders:
        lines = lines_by_order.get(order.id, [])
        if not lines:
            continue
        target = await _compute_kitting_requirement(
            session, order.id, lines, lambda l: l.allocated_qty - l.shipped_qty
        )
        ledger = ledger_by_order.get(order.id, {})
        for material_id, target_qty in target.items():
            reserved = Decimal(ledger[material_id].reserved_qty) if material_id in ledger else Decimal(0)
            if target_qty > reserved:
                shortfalls.append((order, material_id, target_qty - reserved))
                material_ids_needed.add(material_id)

    if not shortfalls:
        return []

    material_rows = (
        await session.execute(select(Material.id, Material.name, Material.unit).where(Material.id.in_(material_ids_needed)))
    ).all()
    material_names = {row.id: row.name for row in material_rows}
    material_units = {row.id: row.unit for row in material_rows}
    substitutes_by_material = await get_ranked_substitutes_by_material(session, material_ids_needed)

    result = [
        OrderAwaitingPackaging(
            order_id=order.id,
            material_id=material_id,
            material_name=material_names.get(material_id, "Unknown material"),
            unit=material_units.get(material_id),
            short_by=short_by,
            order_placed_at=order.order_placed_at,
            due_date=order.collect_by if order.fulfilment_method == OrderFulfilmentMethod.collect else order.ship_by_date,
            platform=order.platform,
            suggested_substitutes=substitutes_by_material.get(material_id, []),
        )
        for order, material_id, short_by in shortfalls
    ]
    result.sort(key=lambda r: r.short_by, reverse=True)
    return result
