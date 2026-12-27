"""Build-and-allocate for one order line.

The case this exists for: a marketplace shows an order shipped, but StockSmith had no stock
to allocate when it synced (order_sync._reconcile_status raises the "no units are allocated
locally" sync_issue). Rather than leave the order to build the product on its own page and
come back to press Allocate, the person does it from the order, per row.

Allocation goes to THIS line, not the FIFO queue builds.create_build normally feeds, so the
units can't be taken by an older open order first. Build and allocation share one
transaction. Deliberately does not ship: the person still presses Ship (and clears any box
check) themselves.
"""

from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.build import Build
from app.models.order import OrderLine
from app.models.product import Product, ProductMaterial
from app.models.variant import ProductVariant
from app.services import allocation, personalisation
from app.services.order_personalisation import check_line_open, shortfall as _line_shortfall
from app.services.buildability import get_resolved_variant_bom
from app.services.builds import create_build


@dataclass
class BuildPreview:
    shortfall: int
    free_stock: int
    suggested_qty: int
    can_build: bool
    reason: str | None
    custom: bool


async def _buildable_reason(session: AsyncSession, line: OrderLine) -> str | None:
    """None when the line's product can be built; otherwise why not, in the user's words."""
    product = await session.get(Product, line.product_id)
    if product is None:
        return "Product not found"
    if product.is_bundle:
        return "This is a bundle: build its components instead"
    if line.variant_id is not None:
        variant = await session.get(ProductVariant, line.variant_id)
        if variant is None or not variant.is_active:
            return "This variation is disabled"
        bom = await get_resolved_variant_bom(session, line.product_id, line.variant_id)
        has_bom = bool(bom)
    else:
        has_bom = (
            await session.execute(
                select(ProductMaterial.id).where(ProductMaterial.product_id == line.product_id).limit(1)
            )
        ).scalar_one_or_none() is not None
    return None if has_bom else "This product has no recipe (BOM), so there is nothing to build from"


async def preview(session: AsyncSession, line: OrderLine) -> BuildPreview:
    await check_line_open(session, line)
    shortfall = _line_shortfall(line)
    free = await allocation.get_line_free_stock(session, line)
    reason = await _buildable_reason(session, line)
    custom = await personalisation.is_custom_line(session, line)
    return BuildPreview(
        shortfall=shortfall,
        free_stock=free,
        suggested_qty=shortfall if custom else max(0, shortfall - free),
        can_build=reason is None,
        reason=reason,
        custom=custom,
    )


async def build_and_allocate(
    session: AsyncSession,
    line: OrderLine,
    qty_built: int,
    qty_failed: int,
    notes: str | None,
    failed_consumption: dict[int, bool] | None = None,
    substitutions: dict[int, int] | None = None,
    failed_units: dict[int, Decimal] | None = None,
) -> Build | None:
    """Builds qty_built units (recording qty_failed as failed) and allocates to this line.
    With nothing to build it just allocates from free stock. Commits.

    A line that needs a unit of its own only ever receives the units built here."""
    await check_line_open(session, line)
    if qty_built < 0 or qty_failed < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Quantities cannot be negative")
    short = _line_shortfall(line)
    if short == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This line is already fully allocated")
    custom = await personalisation.is_custom_line(session, line)
    if custom and qty_built > short:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"This order only needs {short} more: build no more than that for it",
        )

    source = "build-and-allocate"
    build = None
    if qty_built or qty_failed:
        reason = await _buildable_reason(session, line)
        if reason is not None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
        build = await create_build(
            session,
            line.product_id,
            line.variant_id,
            qty_built,
            notes or f"Built for order #{line.order_id}",
            qty_failed=qty_failed,
            failed_consumption=failed_consumption,
            substitutions=substitutions,
            failed_units=failed_units,
            auto_allocate=False,
            commit=False,
        )
        source = f"build#{build.id}"

    granted = await allocation.allocate_line(session, line, source, custom_qty=qty_built if custom else None)
    # A run that only failed, for a personalised line, is still worth recording.
    if granted == 0 and not (custom and qty_built == 0 and qty_failed):
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nothing could be allocated: build at least one unit, or free up stock",
        )
    await session.commit()
    if build is not None:
        await session.refresh(build)
    return build
