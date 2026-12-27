"""The by-hand actions on a personalised order line: tick it, personalise a blank from stock,
move a finished unit to another order, and list the lines that are waiting for one."""

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.allocation_event import AllocationEvent, AllocationEventType
from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Personalisation, Product
from app.schemas.order import BuildTarget
from app.services import allocation, personalisation


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def shortfall(line: OrderLine) -> int:
    return max(0, line.ordered_qty - line.allocated_qty - line.short_shipped_qty)


async def check_line_open(session: AsyncSession, line: OrderLine) -> Order:
    order = await session.get(Order, line.order_id)
    if order is None or order.status in (OrderStatus.shipped, OrderStatus.cancelled):
        raise _bad(f"Cannot change a {order.status.value if order else 'missing'} order")
    if order.pending_marketplace_cancellation:
        raise _bad("The marketplace reports this order as cancelled or unpaid: resolve that first")
    if line.needs_mapping or line.product_id is None:
        raise _bad("Map this line's SKU to a product first")
    return order


async def set_personalised(session: AsyncSession, line: OrderLine, value: bool) -> None:
    order = await check_line_open(session, line)
    if line.personalised == value:
        return
    setting = await personalisation.product_setting(session, line.product_id)
    if not value and line.custom_qty > 0 and setting == Personalisation.optional:
        raise _bad("This line has personalised units: reassign or unassign them first")
    line.personalised = value
    if setting != Personalisation.optional:
        return
    if value:
        # Blank stock already reserved for it goes back: it needs a personalised unit now.
        blank = line.allocated_qty - line.shipped_qty - line.custom_qty
        if blank > 0:
            await allocation.deallocate_line(session, line, blank)
    else:
        await allocation.allocate_order(session, order, source="manual")


async def personalise_from_stock(session: AsyncSession, line: OrderLine, qty: int) -> None:
    await check_line_open(session, line)
    setting = await personalisation.product_setting(session, line.product_id)
    if setting != Personalisation.optional or not line.personalised:
        raise _bad("Only a personalised line on an optionally personalised product can use blank stock")
    free = await allocation.get_line_free_stock(session, line)
    limit = min(free, shortfall(line))
    if qty <= 0 or qty > limit:
        raise _bad(f"Cannot personalise {qty}, only {limit} available")
    await allocation.allocate_line(session, line, "personalise-from-stock", custom_qty=qty)


async def reassign(session: AsyncSession, line: OrderLine, target: OrderLine, qty: int) -> None:
    """Moves finished personalised units to another line waiting for the same item. The units
    stay reserved throughout, so stock totals do not change. The source may be an order the
    marketplace has cancelled: that is what this is for."""
    await check_line_open(session, target)
    source_order = await session.get(Order, line.order_id)
    if source_order is None or source_order.status in (OrderStatus.shipped, OrderStatus.cancelled):
        raise _bad("Cannot move units off a shipped or cancelled order")
    if target.id == line.id or (target.product_id, target.variant_id) != (line.product_id, line.variant_id):
        raise _bad("Choose another order line for the same product and variation")
    if not await personalisation.is_custom_line(session, target):
        raise _bad("That line is not waiting for a personalised unit")
    movable = min(line.custom_qty, shortfall(target))
    if qty <= 0 or qty > movable:
        raise _bad(f"Cannot move {qty}, only {movable} can be moved")

    for row, event_type, sign in ((line, AllocationEventType.deallocate, -1), (target, AllocationEventType.allocate, 1)):
        row.allocated_qty += sign * qty
        row.custom_qty += sign * qty
        session.add(
            AllocationEvent(
                order_line_id=row.id,
                product_id=row.product_id,
                variant_id=row.variant_id,
                event_type=event_type,
                qty=qty,
                source=f"reassign:{line.id}->{target.id}",
            )
        )
    if target.cost_per_unit_snapshot is None:
        target.cost_per_unit_snapshot = line.cost_per_unit_snapshot
    await session.flush()
    for order_id in {line.order_id, target.order_id}:
        order = await session.get(Order, order_id)
        await allocation.finish_allocation(session, order)


async def list_build_targets(session: AsyncSession, product_id: int, variant_id: int | None) -> list[BuildTarget]:
    """Open lines waiting for a personalised unit of this product/variation, oldest first."""
    rows = await session.execute(
        select(OrderLine, Order)
        .join(Order, OrderLine.order_id == Order.id)
        .join(Product, OrderLine.product_id == Product.id)
        .where(
            OrderLine.product_id == product_id,
            OrderLine.variant_id == variant_id,
            OrderLine.needs_mapping.is_(False),
            OrderLine.allocated_qty + OrderLine.short_shipped_qty < OrderLine.ordered_qty,
            Order.status.in_([OrderStatus.pending, OrderStatus.allocated]),
            Order.pending_marketplace_cancellation.is_(False),
            or_(
                Product.personalisation == Personalisation.required,
                (Product.personalisation == Personalisation.optional) & OrderLine.personalised.is_(True),
            ),
        )
        .order_by(Order.order_placed_at, Order.id, OrderLine.id)
    )
    return [
        BuildTarget(
            line_id=line.id,
            order_id=order.id,
            platform=order.platform,
            manual_channel=order.manual_channel,
            external_order_id=order.external_order_id,
            variation_text=line.variation_text,
            shortfall=shortfall(line),
        )
        for line, order in rows.all()
    ]
