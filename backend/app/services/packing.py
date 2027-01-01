"""Packing: the optional Packed step between fully allocated and shipped, and the pack list
(docs/plan-pick-pack.md §5).

Packed is a time on the order, not an OrderStatus: the order stays `allocated` underneath, so
stock, imports and marketplace sync don't know about it.
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import event, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, selectinload

from app.models.kitting import OrderKittingOverride
from app.models.material import Material
from app.models.order import Order, OrderFulfilmentMethod, OrderLine, OrderStatus
from app.services import box_check
from app.services.kitting import _apply_kitting_overrides, _compute_auto_kitting_totals
from app.services.variants import compute_full_sku

# A change to any of these means what's in the parcel may no longer match the order.
_PARCEL_FIELDS = ("product_id", "variant_id", "ordered_qty", "allocated_qty", "short_shipped_qty", "personalised")


@event.listens_for(Session, "before_flush")
def _unpack_changed_orders(session: Session, flush_context, instances) -> None:
    order_ids = {line.order_id for line in [*session.new, *session.deleted] if isinstance(line, OrderLine)}
    for line in session.dirty:
        if isinstance(line, OrderLine) and any(
            inspect(line).attrs[field].history.has_changes() for field in _PARCEL_FIELDS
        ):
            order_ids.add(line.order_id)
    for order_id in order_ids - {None}:
        order = session.get(Order, order_id)
        if order is not None and order.packed_at is not None:
            order.packed_at = None


def _ref(order: Order) -> str:
    return order.external_order_id or str(order.id)


async def _boxes(session: AsyncSession, order: Order, flagged: set[int]) -> list[tuple[str, Decimal]]:
    """The parcel box(es) this order is set to use: materials in box-checked categories."""
    if not flagged:
        return []
    auto = await _compute_auto_kitting_totals(session, order.lines, lambda l: l.ordered_qty)
    overrides = list(
        await session.scalars(select(OrderKittingOverride).where(OrderKittingOverride.order_id == order.id))
    )
    wanted = {m: q for m, q in _apply_kitting_overrides(auto, overrides).items() if m in flagged and q > 0}
    if not wanted:
        return []
    names = dict((await session.execute(select(Material.id, Material.name).where(Material.id.in_(wanted)))).all())
    return sorted((names[m], Decimal(q)) for m, q in wanted.items())


def box_label(boxes: list[tuple[str, Decimal]]) -> str | None:
    return ", ".join(f"{name} × {format(qty.normalize(), 'f')}" for name, qty in boxes) or None


async def box_labels(session: AsyncSession, orders: list[Order]) -> dict[int, str]:
    """For the orders list: what to pack each fully allocated order in."""
    flagged = await box_check.flagged_material_ids(session)
    out = {}
    for order in orders:
        if order.status == OrderStatus.allocated:
            label = box_label(await _boxes(session, order, flagged))
            if label:
                out[order.id] = label
    return out


async def _why_not(session: AsyncSession, order: Order, flagged: set[int]) -> str | None:
    if order.status in (OrderStatus.shipped, OrderStatus.cancelled):
        return f"It has been {order.status.value}."
    if order.status != OrderStatus.allocated:
        return "Not fully allocated."
    if order.pending_marketplace_cancellation:
        return "Cancellation waiting for review."
    if await box_check.order_needs_box_check(session, order, flagged):
        return "Confirm which box it uses first."
    return None


async def _load(session: AsyncSession, order_ids: list[int] | None) -> list[Order]:
    query = select(Order).options(
        selectinload(Order.lines).selectinload(OrderLine.product),
        selectinload(Order.lines).selectinload(OrderLine.variant),
        selectinload(Order.shipping_profile),
    )
    query = query.where(Order.status == OrderStatus.allocated if order_ids is None else Order.id.in_(order_ids))
    return list(await session.scalars(query.execution_options(populate_existing=True)))


async def set_packed(session: AsyncSession, order_ids: list[int], packed: bool) -> tuple[list[int], list[str]]:
    """Marks or unmarks each order. Returns those changed and why any other was left alone."""
    flagged = await box_check.flagged_material_ids(session)
    done, problems = [], []
    for order in await _load(session, order_ids):
        if not packed:
            order.packed_at = None
        elif reason := await _why_not(session, order, flagged):
            problems.append(f"#{_ref(order)}: {reason}")
            continue
        else:
            order.packed_at = order.packed_at or datetime.now(timezone.utc)
        done.append(order.id)
    await session.commit()
    return done, problems


def _due(order: Order) -> datetime | None:
    return order.collect_by if order.fulfilment_method == OrderFulfilmentMethod.collect else order.ship_by_date


async def pack_list(session: AsyncSession, order_ids: list[int] | None) -> tuple[list[dict], list[str]]:
    """What goes in each parcel, soonest due first. No buyer details: the pages get left on a bench."""
    flagged = await box_check.flagged_material_ids(session)
    orders = await _load(session, order_ids)
    orders.sort(key=lambda o: (_due(o) is None, str(_due(o)), str(o.order_placed_at), o.id))
    entries, problems = [], []
    for order in orders:
        if reason := await _why_not(session, order, flagged):
            if order_ids is not None:
                problems.append(f"#{_ref(order)}: {reason}")
            continue
        lines = [
            {
                "id": line.id,
                "name": " · ".join(
                    part
                    for part in (
                        line.product.name if line.product else line.sku,
                        line.variant.variant_name if line.variant else None,
                    )
                    if part
                ),
                "sku": line.sku
                or (
                    compute_full_sku(line.product.sku, line.variant.sku_suffix if line.variant else None)
                    if line.product
                    else None
                ),
                "qty": line.allocated_qty - line.shipped_qty,
                "personalisation": line.variation_text,
            }
            for line in sorted(order.lines, key=lambda l: l.id)
            if line.allocated_qty > line.shipped_qty
        ]
        if not lines:
            continue
        entries.append(
            {
                "order_id": order.id,
                "ref": _ref(order),
                "platform": order.platform,
                "due": _due(order),
                "shipping_profile_name": order.shipping_profile.name if order.shipping_profile else None,
                "packed": order.packed_at is not None,
                "box": box_label(await _boxes(session, order, flagged)),
                "lines": lines,
            }
        )
    return entries, problems
