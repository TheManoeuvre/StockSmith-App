from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.build import Build, BuildFailedConsumption
from app.models.material import Material, MaterialAdjustment
from app.models.material_substitute import MaterialSubstitute, MaterialSubstituteUsage
from app.models.product import Personalisation, Product, ProductMaterial
from app.models.product_stock_event import ProductStockEventType
from app.models.variant import ProductVariant
from app.schemas.product import BomLine
from app.services import listing_push
from app.services.allocation import auto_allocate_after_build
from app.services.buildability import get_resolved_variant_bom
from app.services.costing import recompute_materials
from app.services.material_categories import category_flag
from app.services.stock_events import record_stock_event


async def create_build(
    session: AsyncSession,
    product_id: int,
    variant_id: int | None,
    qty_built: int,
    notes: str | None,
    qty_failed: int = 0,
    failed_consumption: dict[int, bool] | None = None,
    substitutions: dict[int, int] | None = None,
    failed_units: dict[int, Decimal] | None = None,
    auto_allocate: bool = True,
    commit: bool = True,
) -> Build:
    """Records a build event: qty_built units successfully produced, plus qty_failed
    units attempted but not (e.g. a print that failed partway).

    failed_consumption maps material_id -> whether that BOM line was actually consumed
    for the failed qty (a failed print may not have burned through the whole BOM). When
    not given and qty_failed > 0, defaults to "filament consumed, everything else not" —
    the common case for a 3D-print failure, still overridable by passing an explicit map.
    Ignored entirely when qty_failed is 0.

    failed_units maps material_id -> how many units' worth of that material was scrapped
    (qty_required * units is what leaves stock). Defaults to qty_failed for any material not
    listed, which is the old "scrap the full count" behaviour. It lets a partial failure be
    recorded honestly: one coaster of a pair, or a print that died half way (0.5). May be
    fractional; must not be negative. Only applies to materials marked consumed.

    substitutions maps material_id -> substitute_material_id for BOM lines that should
    draw their stock from a curated fallback instead (the pooled *_incl_fallbacks
    capacity already assumes this can happen; this is the flow that actually does it).
    Each target must be an active MaterialSubstitute for that material — the server never
    picks one itself. The stock movement lands on the substitute like any other build
    consumption, plus a MaterialSubstituteUsage row so the swap is traceable later.
    failed_consumption stays keyed by the ORIGINAL material id — it's a per-line decision
    ("did the failed print reach the filament?"), whichever spool that turned out to be.

    auto_allocate=False skips the FIFO grant to the oldest open order lines, and commit=False
    leaves the transaction open: both exist for services/order_line_build.py, which builds
    FOR one specific order line and so must allocate to that line itself, in the same
    transaction, rather than let older orders take the new stock first.
    """
    if qty_built < 0 or qty_failed < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="qty_built/qty_failed cannot be negative")
    if qty_built == 0 and qty_failed == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Must record at least one built or failed unit")

    if any(units < 0 for units in (failed_units or {}).values()):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Scrapped units cannot be negative")

    product = await session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    # Only *active* variants count — a product whose variants have all been disabled is
    # treated the same as a product with no variants at all: build against the base
    # product's own SKU/BOM/stock rather than forcing a (disabled) variant to be picked.
    has_active_variants = (
        await session.execute(
            select(ProductVariant.id).where(
                ProductVariant.product_id == product_id, ProductVariant.is_active.is_(True)
            ).limit(1)
        )
    ).scalar_one_or_none() is not None

    if has_active_variants and variant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="This product has variants — specify a variant_id"
        )
    if not has_active_variants and variant_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="This product has no active variants — omit variant_id"
        )

    # A stock build (one not made for an order line) of a product that must be personalised
    # would be unsellable: every one of its units belongs to an order.
    if auto_allocate and product.personalisation == Personalisation.required:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This product must be built for an order: choose which order it is for",
        )

    variant: ProductVariant | None = None
    if variant_id is not None:
        variant = await session.get(ProductVariant, variant_id)
        if variant is None or variant.product_id != product_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Variant not found")
        if not variant.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot build a disabled variant")
        bom = await get_resolved_variant_bom(session, product_id, variant_id)
    else:
        result = await session.execute(select(ProductMaterial).where(ProductMaterial.product_id == product_id))
        bom = [
            BomLine(material_id=line.material_id, qty_required=Decimal(line.qty_required))
            for line in result.scalars()
        ]

    if not bom:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product has no BOM defined")

    substitutions = substitutions or {}
    bom_material_ids = {line.material_id for line in bom}
    for material_id, substitute_id in substitutions.items():
        if material_id not in bom_material_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Material #{material_id} is not on this BOM, so it can't be substituted",
            )
        is_curated = (
            await session.execute(
                select(MaterialSubstitute.id).where(
                    MaterialSubstitute.material_id == material_id,
                    MaterialSubstitute.substitute_material_id == substitute_id,
                    MaterialSubstitute.is_active.is_(True),
                )
            )
        ).scalar_one_or_none() is not None
        if not is_curated:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Material #{substitute_id} is not an active fallback for material #{material_id}",
            )

    def consumed_material_id(material_id: int) -> int:
        return substitutions.get(material_id, material_id)

    materials_by_id = {
        m.id: m
        for m in (
            await session.execute(
                select(Material).where(
                    Material.id.in_(bom_material_ids | {consumed_material_id(mid) for mid in bom_material_ids})
                )
            )
        ).scalars()
    }

    # Priced now, before the consumption below moves the materials' stock and costs on.
    # build_cost is what this build really draws (fallbacks included); bom_cost is the BOM as
    # written, which is what stock built before the average existed was costed at.
    build_cost = sum(
        (
            line.qty_required * Decimal(materials_by_id[consumed_material_id(line.material_id)].avg_unit_cost)
            for line in bom
        ),
        start=Decimal(0),
    )
    bom_cost = sum(
        (line.qty_required * Decimal(materials_by_id[line.material_id].avg_unit_cost) for line in bom),
        start=Decimal(0),
    )

    if qty_failed > 0 and failed_consumption is None:
        # Which materials a failed print still burns is a property of the category now, not a
        # hardcoded "filament". A user-created category can carry the same flag, and filament
        # can have it taken away.
        failed_consumption = {
            line.material_id: category_flag(materials_by_id[line.material_id], "consumed_on_failed_build")
            for line in bom
        }

    build = Build(product_id=product_id, variant_id=variant_id, qty_built=qty_built, qty_failed=qty_failed, notes=notes)
    session.add(build)
    await session.flush()

    # Tallied per ORIGINAL material so the usage row can say how much of the fallback the
    # whole build drew (built + failed-but-consumed), across every line on that material.
    substituted_qty: dict[int, Decimal] = {}

    def substitution_note(material_id: int) -> str:
        if material_id not in substitutions:
            return ""
        return f" (in place of {materials_by_id[material_id].name})"

    for line in bom:
        qty_delta = -(Decimal(qty_built) * line.qty_required)
        if qty_delta != 0:
            session.add(
                MaterialAdjustment(
                    material_id=consumed_material_id(line.material_id),
                    qty_delta=qty_delta,
                    reason=f"Build #{build.id}{substitution_note(line.material_id)}",
                    product_id=product_id,
                    variant_id=variant_id,
                )
            )
            if line.material_id in substitutions:
                substituted_qty[line.material_id] = substituted_qty.get(line.material_id, Decimal(0)) - qty_delta

    if qty_failed > 0:
        for line in bom:
            was_consumed = failed_consumption.get(line.material_id, False) if failed_consumption else False
            # The material actually burned — the fallback when one was chosen — so the
            # cost snapshot prices what really left the shelf.
            material = materials_by_id[consumed_material_id(line.material_id)]
            units_scrapped = Decimal((failed_units or {}).get(line.material_id, qty_failed))
            qty_consumed = units_scrapped * line.qty_required if was_consumed else Decimal(0)
            if was_consumed and qty_consumed != 0:
                session.add(
                    MaterialAdjustment(
                        material_id=material.id,
                        qty_delta=-qty_consumed,
                        reason=f"Build #{build.id} (failed units){substitution_note(line.material_id)}",
                        product_id=product_id,
                        variant_id=variant_id,
                    )
                )
                if line.material_id in substitutions:
                    substituted_qty[line.material_id] = substituted_qty.get(line.material_id, Decimal(0)) + qty_consumed
            session.add(
                BuildFailedConsumption(
                    build_id=build.id,
                    material_id=material.id,
                    was_consumed=was_consumed,
                    qty_consumed=qty_consumed,
                    unit_cost_snapshot=Decimal(material.avg_unit_cost),
                )
            )

    for material_id, substitute_id in substitutions.items():
        session.add(
            MaterialSubstituteUsage(
                material_id=material_id,
                substitute_material_id=substitute_id,
                qty=substituted_qty.get(material_id, Decimal(0)),
                build_id=build.id,
            )
        )

    material_ids = {consumed_material_id(line.material_id) for line in bom}
    try:
        await recompute_materials(session, material_ids)
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Insufficient material stock for this build"
        )

    owner = variant if variant is not None else product
    if qty_built > 0:
        # Blend this build's real cost into the finished stock's running average. Only once a
        # fallback has been drawn (or the average already exists): a plain build costs what
        # the BOM says, which COGS already resolves, so those products are left untouched.
        if substitutions or owner.avg_unit_cost is not None:
            old_cost = Decimal(owner.avg_unit_cost) if owner.avg_unit_cost is not None else bom_cost
            owner.avg_unit_cost = (
                Decimal(owner.current_stock) * old_cost + Decimal(qty_built) * build_cost
            ) / (Decimal(owner.current_stock) + Decimal(qty_built))
        owner.current_stock += qty_built
        listing_push.enqueue_for_owner(owner)
        record_stock_event(
            session,
            product_id=product_id,
            variant_id=variant_id,
            event_type=ProductStockEventType.build_success,
            qty_delta=qty_built,
            running_balance=owner.current_stock,
            reason=notes,
            source_build_id=build.id,
        )

    if qty_failed > 0:
        # A failed build never touches current_stock — material was consumed but no
        # usable unit resulted — so qty_delta is 0 and running_balance is unchanged.
        # Still gets its own row so the failure (and the material burned on it) shows up
        # in the same timeline as everything else touching this product.
        record_stock_event(
            session,
            product_id=product_id,
            variant_id=variant_id,
            event_type=ProductStockEventType.build_failed,
            qty_delta=0,
            running_balance=owner.current_stock,
            reason=notes,
            source_build_id=build.id,
        )

    if qty_built > 0 and auto_allocate:
        await auto_allocate_after_build(session, product_id, variant_id, source=f"build#{build.id}")

    if commit:
        await session.commit()
        await session.refresh(build)
    else:
        await session.flush()
    return build
