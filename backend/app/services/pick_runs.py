"""Making and working through pick lists (docs/plan-pick-pack.md §4).

A tick is a placement move into Awaiting Orders, so stock totals never change here, and shipping
already takes from Awaiting Orders first.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.kitting import DefaultKittingMaterial, OrderKittingAllocation
from app.models.material import Material
from app.models.order import Order, OrderLine, OrderStatus
from app.models.pick_run import PickLineState, PickRun, PickRunLine, PickRunOrder
from app.models.product import Product
from app.models.variant import ProductVariant
from app.services import box_check, placements
from app.services import locations as locs
from app.services.placement_hooks import ItemRef, _take_order

ZERO = Decimal(0)


def _bad(detail: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


def _ref(line: PickRunLine) -> ItemRef:
    return ItemRef(line.material_id, line.product_id, line.variant_id)


def _num(value: Decimal) -> str:
    return format(Decimal(value).normalize(), "f")


# --- Which orders can be picked -------------------------------------------------------------


async def _lines_of(session: AsyncSession, order_ids) -> dict[int, list[OrderLine]]:
    out: dict[int, list[OrderLine]] = {i: [] for i in order_ids}
    rows = await session.scalars(select(OrderLine).where(OrderLine.order_id.in_(out)).order_by(OrderLine.id))
    for line in rows:
        out[line.order_id].append(line)
    return out


async def _why_not(session: AsyncSession, order: Order, lines: list[OrderLine], flagged: set[int]) -> str | None:
    if order.status not in box_check.ACTIVE_STATUSES:
        return f"It has been {order.status.value}."
    if order.packed_at is not None and order.status == OrderStatus.allocated:
        return "Already packed."
    if order.pending_marketplace_cancellation:
        return "Cancellation waiting for review."
    if order.marketplace_shipped_at is not None:
        return "The store shows it as shipped."
    if any(l.needs_mapping for l in lines):
        return "Some items aren’t mapped to a product."
    if any(l.allocated_qty < l.ordered_qty - l.short_shipped_qty for l in lines):
        return "Not fully allocated."
    if not any(l.allocated_qty > l.shipped_qty for l in lines):
        return "Nothing left to send."
    if await box_check.order_needs_box_check(session, order, flagged):
        return "Confirm which box it uses first."
    return None


async def _on_open_list(session: AsyncSession) -> dict[int, int]:
    """order id -> the open list it is on. It can't go on another, or it'd be collected twice."""
    rows = await session.execute(
        select(PickRunOrder.order_id, PickRunOrder.run_id)
        .join(PickRun, PickRun.id == PickRunOrder.run_id)
        .where(PickRun.finished_at.is_(None))
    )
    return dict(rows.all())


async def _picked_already(session: AsyncSession) -> set[int]:
    """Orders fully picked on a finished list: "Pick ready orders" passes over them."""
    unpicked: dict[int, set[int]] = {}  # run -> orders with something not collected
    for line in await session.scalars(
        select(PickRunLine).where(PickRunLine.state.in_([PickLineState.to_pick, PickLineState.not_found]))
    ):
        unpicked.setdefault(line.run_id, set()).update(o for o, _ in line.orders)
    rows = await session.execute(
        select(PickRunOrder.order_id, PickRunOrder.run_id)
        .join(PickRun, PickRun.id == PickRunOrder.run_id)
        .where(PickRun.finished_at.is_not(None))
    )
    return {order_id for order_id, run_id in rows if order_id not in unpicked.get(run_id, set())}


@dataclass
class Readiness:
    ready: list[int]
    excluded: dict[int, str]


async def readiness(session: AsyncSession) -> Readiness:
    """What "Pick ready orders" would take, and why each other open order is left out."""
    orders = (
        await session.scalars(
            select(Order)
            .where(Order.status.in_(box_check.ACTIVE_STATUSES))
            .order_by(Order.ship_by_date.is_(None), Order.ship_by_date, Order.order_placed_at, Order.id)
        )
    ).all()
    lines = await _lines_of(session, [o.id for o in orders])
    flagged = await box_check.flagged_material_ids(session)
    listed, picked = await _on_open_list(session), await _picked_already(session)
    result = Readiness([], {})
    for order in orders:
        reason = await _why_not(session, order, lines[order.id], flagged)
        if order.id in listed:
            reason = f"On pick list #{listed[order.id]}."
        elif reason is None and order.id in picked:
            reason = "Already picked."
        if reason is None:
            result.ready.append(order.id)
        else:
            result.excluded[order.id] = reason
    return result


# --- Making a list --------------------------------------------------------------------------


@dataclass
class _Need:
    """What a set of orders needs of each item: blank stock in shares, personalised units apart."""

    shares: dict[ItemRef, list[list]]
    personalised: list[tuple[ItemRef, int, Decimal, str | None]]


async def _need(session: AsyncSession, order_ids: list[int]) -> _Need:
    need = _Need({}, [])
    lines = await _lines_of(session, order_ids)

    def share(ref: ItemRef, order_id: int, qty: Decimal) -> None:
        shares = need.shares.setdefault(ref, [])
        if shares and shares[-1][0] == order_id:
            shares[-1][1] += qty
        else:
            shares.append([order_id, qty])

    for order_id in order_ids:
        for line in lines[order_id]:
            qty = line.allocated_qty - line.shipped_qty
            if line.product_id is None or line.needs_mapping or qty <= 0:
                continue
            ref = ItemRef(product_id=line.product_id, variant_id=line.variant_id)
            custom = min(line.custom_qty, qty)
            if custom:
                need.personalised.append((ref, order_id, Decimal(custom), line.variation_text))
            if qty > custom:
                share(ref, order_id, Decimal(qty - custom))
    # What goes in every parcel (labels and the like) is to hand where you pack, so isn't walked for.
    at_the_bench = select(DefaultKittingMaterial.material_id)
    packaging = await session.scalars(
        select(OrderKittingAllocation)
        .where(
            OrderKittingAllocation.order_id.in_(order_ids),
            OrderKittingAllocation.reserved_qty > 0,
            OrderKittingAllocation.material_id.not_in(at_the_bench),
        )
        .order_by(OrderKittingAllocation.id)
    )
    by_order: dict[int, list] = {}
    for row in packaging:
        by_order.setdefault(row.order_id, []).append(row)
    for order_id in order_ids:
        for row in by_order.get(order_id, []):
            share(ItemRef(material_id=row.material_id), order_id, Decimal(row.reserved_qty))
    return need


def _split(shares: list[list], qty: Decimal) -> tuple[list[list], list[list]]:
    """Takes ``qty`` off the front of the shares: (taken, left)."""
    taken, left = [], []
    for order_id, amount in shares:
        amount = Decimal(amount)
        part = min(amount, qty)
        qty -= part
        if part > 0:
            taken.append([order_id, part])
        if amount > part:
            left.append([order_id, amount - part])
    return taken, left


def _stored(shares: list[list]) -> list[list]:
    return [[order_id, _num(qty)] for order_id, qty in shares]


async def _spoken_for(session: AsyncSession) -> dict[tuple[ItemRef, int], Decimal]:
    """Stock that open lists have asked someone to take but that hasn't been ticked yet."""
    out: dict[tuple[ItemRef, int], Decimal] = {}
    rows = await session.scalars(
        select(PickRunLine)
        .join(PickRun, PickRun.id == PickRunLine.run_id)
        .where(PickRun.finished_at.is_(None), PickRunLine.state == PickLineState.to_pick)
    )
    for line in rows:
        if line.location_id is not None:
            key = (_ref(line), line.location_id)
            out[key] = out.get(key, ZERO) + Decimal(line.qty)
    return out


async def _sources(
    session: AsyncSession, ref: ItemRef, qty: Decimal, awaiting: set[int], taken: dict, skip: set
) -> tuple[list[tuple[int, Decimal]], Decimal]:
    """Where to get ``qty`` from: the primary place, then the fullest others, the same order a
    shipment deducts in. Returns the places and what none of them can cover."""
    out: list[tuple[int, Decimal]] = []
    rows = [r for r in await placements.item_placements(session, ref) if r.location_id not in awaiting]
    for row in _take_order(rows, set()):
        free = Decimal(row.qty or 0) - taken.get((ref, row.location_id), ZERO)
        part = min(qty, free)
        if row.location_id in skip or part <= 0:
            continue
        out.append((row.location_id, part))
        qty -= part
    return out, qty


async def create(session: AsyncSession, order_ids: list[int] | None) -> PickRun:
    """A new list for these orders, or for every ready one when None."""
    if order_ids is None:
        order_ids = (await readiness(session)).ready
        if not order_ids:
            raise _bad("No orders are ready to pick.")
    else:
        order_ids = list(dict.fromkeys(order_ids))
        if not order_ids:
            raise _bad("Choose at least one order.")
        found = {o.id: o for o in await session.scalars(select(Order).where(Order.id.in_(order_ids)))}
        lines = await _lines_of(session, order_ids)
        flagged = await box_check.flagged_material_ids(session)
        listed = await _on_open_list(session)
        for order_id in order_ids:
            if order_id not in found:
                raise _bad(f"Order #{order_id} doesn’t exist.", status.HTTP_404_NOT_FOUND)
            if order_id in listed:
                raise _bad(f"Order #{order_id} is already on pick list #{listed[order_id]}.", status.HTTP_409_CONFLICT)
            reason = await _why_not(session, found[order_id], lines[order_id], flagged)
            if reason:
                raise _bad(f"Order #{order_id} can’t be picked: {reason}")

    need = await _need(session, order_ids)
    # Orders on other lists have first claim on what is in Awaiting Orders: it was picked for them.
    active = select(Order.id).where(Order.status.in_(box_check.ACTIVE_STATUSES))
    others = list(
        await session.scalars(
            select(PickRunOrder.order_id)
            .where(PickRunOrder.order_id.in_(active), PickRunOrder.order_id.not_in(order_ids))
            .distinct()
        )
    )
    claimed = (await _need(session, others)).shares
    every_open = (await _need(session, list(await session.scalars(active)))).personalised
    custom: dict[ItemRef, Decimal] = {}
    for ref, _, qty, _ in every_open:
        custom[ref] = custom.get(ref, ZERO) + qty

    awaiting = await placements.awaiting_ids(session)
    spoken_for = await _spoken_for(session)
    run = PickRun()
    session.add(run)
    await session.flush()
    session.add_all(PickRunOrder(run_id=run.id, order_id=i) for i in order_ids)

    def line(ref: ItemRef, location_id, qty, shares, state=PickLineState.to_pick, note=None) -> None:
        session.add(
            PickRunLine(
                run_id=run.id,
                location_id=location_id,
                qty=qty,
                state=state,
                orders=_stored(shares),
                note=note,
                **ref.event_fields(),
            )
        )

    for ref, order_id, qty, text in need.personalised:
        line(ref, None, qty, [[order_id, qty]], PickLineState.already, text or "Personalised")

    for ref, shares in need.shares.items():
        total = sum(q for _, q in shares)
        held = sum(
            (Decimal(r.qty or 0) for r in await placements.item_placements(session, ref) if r.location_id in awaiting),
            ZERO,
        )
        spare = held - custom.get(ref, ZERO) - sum((q for _, q in claimed.get(ref, [])), ZERO)
        already = min(total, max(spare, ZERO))
        if already > 0:
            taken, shares = _split(shares, already)
            line(ref, None, already, taken, PickLineState.already)
        sources, rest = await _sources(session, ref, total - already, awaiting, spoken_for, set())
        for location_id, qty in sources:
            taken, shares = _split(shares, qty)
            line(ref, location_id, qty, taken)
        if rest > 0:
            line(ref, None, rest, shares)
    await session.commit()
    return run


# --- Working through it ---------------------------------------------------------------------


async def get_run(session: AsyncSession, run_id: int) -> PickRun:
    run = await session.get(PickRun, run_id)
    if run is None:
        raise _bad("Pick list not found", status.HTTP_404_NOT_FOUND)
    return run


async def _open_line(session: AsyncSession, run_id: int, line_id: int) -> PickRunLine:
    run = await get_run(session, run_id)
    if run.finished_at is not None:
        raise _bad("This pick list is finished.", status.HTTP_409_CONFLICT)
    line = await session.get(PickRunLine, line_id)
    if line is None or line.run_id != run_id:
        raise _bad("Line not found", status.HTTP_404_NOT_FOUND)
    return line


async def _awaiting_id(session: AsyncSession) -> int:
    return (await locs.awaiting_orders_location(session)).id


async def pick(session: AsyncSession, run_id: int, line_id: int, found: Decimal | None = None) -> None:
    """Ticks a line. ``found`` below the line's quantity moves that many and looks elsewhere for
    the rest. The short place's recorded figure is left alone: that is a stock take's job."""
    line = await _open_line(session, run_id, line_id)
    if line.state is not PickLineState.to_pick:
        return  # a second tap, or the other device got there first
    wanted = Decimal(line.qty)
    found = wanted if found is None else found
    if found < 0 or found > wanted:
        raise _bad(f"Enter a number from 0 to {_num(wanted)}.")
    ref = _ref(line)
    item = await placements.resolve_item(session, ref)
    if item.whole_numbers and found != found.to_integral_value():
        raise _bad("This item is counted in whole units.")
    if found > 0:
        await placements.pick_into(
            session, ref, line.location_id, await _awaiting_id(session), found, f"Pick list #{run_id}"
        )
    taken, short = _split(line.orders, found)
    line.qty, line.orders = found, _stored(taken)
    line.state = PickLineState.picked if found > 0 else PickLineState.not_found
    if found < wanted:
        await session.flush()
        await _find_elsewhere(session, line, wanted - found, short)
    await session.commit()


async def _find_elsewhere(session: AsyncSession, line: PickRunLine, qty: Decimal, shares: list[list]) -> None:
    ref = _ref(line)
    awaiting = await placements.awaiting_ids(session)
    tried = {
        other.location_id
        for other in await session.scalars(select(PickRunLine).where(PickRunLine.run_id == line.run_id))
        if _ref(other) == ref and other.state is not PickLineState.already
    }

    def add(location_id, amount, part, state=PickLineState.to_pick) -> None:
        session.add(
            PickRunLine(
                run_id=line.run_id,
                location_id=location_id,
                qty=amount,
                state=state,
                orders=_stored(part),
                split_from_id=line.id,
                **ref.event_fields(),
            )
        )

    sources, rest = await _sources(session, ref, qty, awaiting, await _spoken_for(session), tried)
    for location_id, amount in sources:
        part, shares = _split(shares, amount)
        add(location_id, amount, part)
    if rest > 0 and None not in tried:
        item = await placements.resolve_item(session, ref)
        placed = sum((Decimal(r.qty or 0) for r in await placements.item_placements(session, ref)), ZERO)
        loose = min(rest, max(item.total - placed, ZERO))
        if loose > 0:
            part, shares = _split(shares, loose)
            add(None, loose, part)
            rest -= loose
    if rest > 0:
        add(None, rest, shares, PickLineState.not_found)


async def unpick(session: AsyncSession, run_id: int, line_id: int) -> None:
    """Unticks a line: the stock goes back, and any remainder not yet acted on is merged in."""
    line = await _open_line(session, run_id, line_id)
    if line.state not in (PickLineState.picked, PickLineState.not_found):
        return
    if line.state is PickLineState.picked:
        await placements.put_back(
            session, _ref(line), line.location_id, await _awaiting_id(session), Decimal(line.qty),
            f"Pick list #{run_id}: unticked",
        )
    children = await session.scalars(
        select(PickRunLine).where(
            PickRunLine.split_from_id == line.id,
            PickRunLine.state.in_([PickLineState.to_pick, PickLineState.not_found]),
        )
    )
    qty, shares = Decimal(line.qty), [[o, Decimal(q)] for o, q in line.orders]
    for child in children:
        qty += Decimal(child.qty)
        for order_id, amount in child.orders:
            match = next((s for s in shares if s[0] == order_id), None)
            if match:
                match[1] += Decimal(amount)
            else:
                shares.append([order_id, Decimal(amount)])
        await session.delete(child)
    line.qty, line.orders, line.state = qty, _stored(shares), PickLineState.to_pick
    await session.commit()


async def pick_all(session: AsyncSession, run_id: int) -> list[str]:
    """For a list picked on paper. A line that can't move is left unticked and explained."""
    run = await get_run(session, run_id)
    if run.finished_at is not None:
        raise _bad("This pick list is finished.", status.HTTP_409_CONFLICT)
    ids = list(
        await session.scalars(
            select(PickRunLine.id).where(PickRunLine.run_id == run_id, PickRunLine.state == PickLineState.to_pick)
        )
    )
    problems: list[str] = []
    for line_id in ids:
        try:
            await pick(session, run_id, line_id)
        except HTTPException as exc:
            problems.append(str(exc.detail))
    return problems


async def finish(session: AsyncSession, run_id: int) -> None:
    run = await get_run(session, run_id)
    if run.finished_at is None:
        run.finished_at = datetime.now(timezone.utc)
        await session.commit()


# --- Reading --------------------------------------------------------------------------------


async def read(session: AsyncSession, run_id: int) -> dict:
    """The list in walk order, "no location" after the shelves."""
    run = await get_run(session, run_id)
    nodes = await locs.load_nodes(session)
    order_ids = list(
        await session.scalars(select(PickRunOrder.order_id).where(PickRunOrder.run_id == run_id).order_by(PickRunOrder.id))
    )
    # The number the person knows the order by: the store's, or ours.
    refs = {
        o.id: o.external_order_id or str(o.id)
        for o in await session.scalars(select(Order).where(Order.id.in_(order_ids)))
    }
    lines = list(await session.scalars(select(PickRunLine).where(PickRunLine.run_id == run_id)))
    out = []
    for line in lines:
        sku = None
        if line.material_id is not None:
            material = await session.get(Material, line.material_id)
            name, unit = material.name, material.unit
        else:
            product = await session.get(Product, line.product_id)
            name, unit, sku = product.name, "each", product.sku
            if line.variant_id is not None:
                variant = await session.get(ProductVariant, line.variant_id)
                name = f"{product.name} — {variant.variant_name}"
        out.append(
            {
                "id": line.id,
                "material_id": line.material_id,
                "product_id": line.product_id,
                "variant_id": line.variant_id,
                "name": name,
                "sku": sku,
                "unit": unit,
                "location_id": line.location_id,
                "location_path": locs.path_names(nodes, line.location_id) if line.location_id else None,
                "qty": Decimal(line.qty),
                "state": line.state,
                "orders": [{"order_id": o, "ref": refs.get(o, str(o)), "qty": Decimal(q)} for o, q in line.orders],
                "note": line.note,
            }
        )
    out.sort(
        key=lambda l: (
            l["location_id"] is None,
            locs.path_sort_key(nodes, l["location_id"]) if l["location_id"] else [],
            l["name"].lower(),
            l["id"],
        )
    )
    return {
        "id": run.id,
        "created_at": run.created_at,
        "finished_at": run.finished_at,
        "order_ids": order_ids,
        "order_refs": [refs[i] for i in order_ids if i in refs],
        "lines": out,
    }


async def open_runs(session: AsyncSession) -> list[dict]:
    runs = await session.scalars(select(PickRun).where(PickRun.finished_at.is_(None)).order_by(PickRun.id.desc()))
    out = []
    for run in list(runs):
        states = list(await session.scalars(select(PickRunLine.state).where(PickRunLine.run_id == run.id)))
        orders = list(await session.scalars(select(PickRunOrder.order_id).where(PickRunOrder.run_id == run.id)))
        out.append(
            {
                "id": run.id,
                "created_at": run.created_at,
                "order_count": len(orders),
                "picked": sum(s is PickLineState.picked for s in states),
                "to_pick": sum(s is PickLineState.to_pick for s in states),
            }
        )
    return out
