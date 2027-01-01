"""The optional Packed step: which orders can be marked, what undoes it, where they sort."""

from datetime import datetime, timedelta, timezone

from app.models.order import Order, OrderLine, OrderStatus
from app.models.product import Product
from app.routers.orders import list_orders
from app.services import packing

_DUE = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)


async def _order(session, *, ordered: int = 2, allocated: int = 2, due_in: int = 1) -> Order:
    product = Product(name="Opener", sku=f"OP-{due_in}-{ordered}-{allocated}")
    session.add(product)
    await session.flush()
    order = Order(
        status=OrderStatus.allocated if allocated == ordered else OrderStatus.pending,
        ship_by_date=_DUE + timedelta(days=due_in),
    )
    order.lines = [OrderLine(product_id=product.id, ordered_qty=ordered, allocated_qty=allocated)]
    session.add(order)
    await session.commit()
    return order


async def test_only_fully_allocated_orders_can_be_packed(session):
    ready = await _order(session)
    short = await _order(session, allocated=1)

    done, problems = await packing.set_packed(session, [ready.id, short.id], True)

    assert done == [ready.id]
    assert problems == [f"#{short.id}: Not fully allocated."]
    assert ready.packed_at is not None
    assert short.packed_at is None


async def test_packed_can_be_undone(session):
    order = await _order(session)
    await packing.set_packed(session, [order.id], True)
    await packing.set_packed(session, [order.id], False)
    assert order.packed_at is None


async def test_changing_the_items_clears_packed(session):
    order = await _order(session)
    await packing.set_packed(session, [order.id], True)

    order.lines[0].ordered_qty = 3
    await session.commit()

    await session.refresh(order)
    assert order.packed_at is None


async def test_shipping_keeps_the_packed_time(session):
    order = await _order(session)
    await packing.set_packed(session, [order.id], True)

    order.lines[0].shipped_qty = 2
    order.status = OrderStatus.shipped
    await session.commit()

    await session.refresh(order)
    assert order.packed_at is not None


async def test_packed_sorts_first_then_awaiting_packing_then_the_rest(session):
    short = await _order(session, allocated=1, due_in=0)
    unpacked = await _order(session, due_in=1)
    packed = await _order(session, ordered=1, allocated=1, due_in=5)
    await packing.set_packed(session, [packed.id], True)

    page = await list_orders(limit=50, offset=0, session=session)

    assert [o.id for o in page.items] == [packed.id, unpacked.id, short.id]


async def test_pack_list_is_soonest_due_first_and_skips_short_orders(session):
    later = await _order(session, due_in=3)
    sooner = await _order(session, ordered=1, allocated=1, due_in=1)
    short = await _order(session, allocated=1, due_in=0)

    entries, problems = await packing.pack_list(session, None)
    assert [e["order_id"] for e in entries] == [sooner.id, later.id]
    assert problems == []
    assert entries[1]["lines"][0] | {"id": 0} == {
        "id": 0,
        "name": "Opener",
        "sku": "OP-3-2-2",
        "qty": 2,
        "personalisation": None,
    }

    _, problems = await packing.pack_list(session, [short.id])
    assert problems == [f"#{short.id}: Not fully allocated."]
