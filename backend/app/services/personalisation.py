"""Which order lines need a unit of their own, and writing off units nobody else can have."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import OrderLine
from app.models.product import Personalisation, Product
from app.models.product_stock_event import ProductStockEventType
from app.models.stock_adjustment import StockAdjustment, StockAdjustmentMode
from app.models.variant import ProductVariant
from app.services import listing_push
from app.services.stock_events import record_stock_event


def needs_custom_unit(setting: Personalisation, personalised: bool) -> bool:
    """A line that generic stock must never fill automatically."""
    return setting == Personalisation.required or (setting == Personalisation.optional and personalised)


async def product_setting(session: AsyncSession, product_id: int | None) -> Personalisation:
    product = await session.get(Product, product_id) if product_id is not None else None
    return product.personalisation if product is not None else Personalisation.none


async def is_custom_line(session: AsyncSession, line: OrderLine) -> bool:
    return needs_custom_unit(await product_setting(session, line.product_id), line.personalised)


async def write_off(
    session: AsyncSession, owner: Product | ProductVariant, line: OrderLine, qty: int, reason: str
) -> None:
    """Takes `qty` already-released custom units out of stock, with an entry in its history."""
    if qty <= 0:
        return
    owner.current_stock -= qty
    adjustment = StockAdjustment(
        product_id=line.product_id,
        variant_id=line.variant_id,
        mode=StockAdjustmentMode.adjust,
        qty_delta=-qty,
        reason=reason,
    )
    session.add(adjustment)
    await session.flush()
    record_stock_event(
        session,
        product_id=line.product_id,
        variant_id=line.variant_id,
        event_type=ProductStockEventType.adjustment,
        qty_delta=-qty,
        running_balance=owner.current_stock,
        reason=reason,
        source_adjustment_id=adjustment.id,
    )
    listing_push.enqueue_for_owner(owner)
