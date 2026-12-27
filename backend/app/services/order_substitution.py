from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderLine
from app.models.order_substitution import OrderLineSubstitution
from app.models.product import Product
from app.models.variant import ProductVariant
from app.services import allocation

"""Order line substitution — "customer wants something different". Always a split (see
OrderLineSubstitution's own docstring): qty units move off an existing line onto a new
one pointed at the replacement, and can be undone at any point before the substituted
units ship. The replacement is either another variation of the same product or a
different product altogether (slate coasters -> ceramic coasters). Either way the new
line keeps the original's unit price: the customer agreed a price, and a swap doesn't
reprice it. Cost of goods follows the replacement, since that's what actually gets
made and shipped."""


async def _resolve_target(
    session: AsyncSession, line: OrderLine, product_id: int | None, variant_id: int | None
) -> tuple[int, int | None]:
    """Work out (product_id, variant_id) for the replacement and validate it. A variation is
    mandatory when the chosen product has active ones — a bare-product line would bypass
    per-variant stock and BOMs — and optional (None) when it has none."""
    if variant_id is not None:
        variant = await session.get(ProductVariant, variant_id)
        if variant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Variant not found")
        if product_id is not None and product_id != variant.product_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Variation does not belong to the chosen product"
            )
        return variant.product_id, variant.id

    if product_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a product or variation")
    if await session.get(Product, product_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    has_active_variants = await session.scalar(
        select(func.count())
        .select_from(ProductVariant)
        .where(ProductVariant.product_id == product_id, ProductVariant.is_active.is_(True))
    )
    if has_active_variants:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a variation of that product")
    return product_id, None


async def substitute_line(
    session: AsyncSession,
    line: OrderLine,
    variant_id: int | None,
    qty: int,
    reason: str | None,
    product_id: int | None = None,
) -> OrderLine:
    if line.product_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Line has no product to substitute")

    target_product_id, target_variant_id = await _resolve_target(session, line, product_id, variant_id)
    if target_product_id == line.product_id and target_variant_id == line.variant_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Line is already this product")

    available = line.ordered_qty - line.shipped_qty - line.short_shipped_qty
    if qty <= 0 or qty > available:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot substitute {qty}, only {available} not yet shipped",
        )

    if line.custom_qty > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This line has personalised units: reassign or unassign them first",
        )

    order = await session.get(Order, line.order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    await allocation.apply_ordered_qty_change(session, line, line.ordered_qty - qty, allow_zero=True)

    new_line = OrderLine(
        order_id=line.order_id,
        product_id=target_product_id,
        variant_id=target_variant_id,
        ordered_qty=qty,
        unit_price=line.unit_price,
        currency=line.currency,
        external_line_id=None,
        sku=None,
        needs_mapping=False,
        variation_text=line.variation_text,
        personalised=line.personalised,
        external_listing_id=line.external_listing_id,
    )
    session.add(new_line)
    await session.flush()

    session.add(
        OrderLineSubstitution(
            original_line_id=line.id,
            new_line_id=new_line.id,
            qty=qty,
            reason=reason,
        )
    )

    await allocation.allocate_order(session, order, source="substitution")
    return new_line


async def undo_substitution(session: AsyncSession, substitution: OrderLineSubstitution) -> None:
    if substitution.reverted_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Substitution already undone")

    new_line = await session.get(OrderLine, substitution.new_line_id)
    original_line = await session.get(OrderLine, substitution.original_line_id)
    if new_line is None or original_line is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Substitution's lines not found")
    if new_line.shipped_qty > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot undo: some substituted units have already shipped",
        )

    if new_line.custom_qty > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot undo: reassign or unassign the personalised units first",
        )

    if new_line.allocated_qty > 0:
        await allocation.deallocate_line(session, new_line, new_line.allocated_qty)

    reverted_qty = new_line.ordered_qty
    new_line.ordered_qty = 0
    await allocation.apply_ordered_qty_change(
        session, original_line, original_line.ordered_qty + reverted_qty, allow_zero=True
    )

    substitution.reverted_qty = reverted_qty
    substitution.reverted_at = datetime.now(timezone.utc)

    order = await session.get(Order, original_line.order_id)
    if order is not None:
        await allocation.allocate_order(session, order, source="substitution-undo")

    # The emptied line is only worth keeping if a later substitution split it further —
    # that row points at it as original_line_id and would cascade away with it. Otherwise
    # drop it, so a substitute → undo → substitute again cycle doesn't leave blank rows
    # behind (see OrderLineSubstitution's docstring).
    still_split = await session.scalar(
        select(func.count())
        .select_from(OrderLineSubstitution)
        .where(OrderLineSubstitution.original_line_id == new_line.id, OrderLineSubstitution.reverted_at.is_(None))
    )
    if not still_split:
        await session.delete(new_line)
        await session.flush()
