"""Placing stock in locations, moving it, and reading where an item is kept
(docs/plan-locations.md §3, §4.2, §5).

Nothing here changes an item's total — placements sit beside the stock ledger. The automatic
follow-the-stock behaviour for single-placement items is in services/placement_hooks.py.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.location import Location, PlacementEvent, PlacementEventKind, PutAwayOptOut, StockLimit, StockPlacement, TopUpSkip
from app.models.material import Material
from app.models.product import Product
from app.models.variant import ProductVariant
from app.services import locations as locs
from app.services.placement_hooks import ItemRef, awaiting_ids_query
from app.services.validation import validate_qty_for_unit

ZERO = Decimal(0)


def _bad(detail: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=code, detail=detail)


# --- Items ----------------------------------------------------------------------------------


@dataclass
class ItemInfo:
    ref: ItemRef
    name: str
    sku: str | None
    unit: str
    total: Decimal
    whole_numbers: bool


async def resolve_item(session: AsyncSession, ref: ItemRef) -> ItemInfo:
    """Checks the reference is well-formed and returns the item's name, unit and stock total."""
    if ref.material_id is not None:
        if ref.product_id is not None or ref.variant_id is not None:
            raise _bad("Choose either a material or a product, not both.")
        material = await session.get(Material, ref.material_id)
        if material is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Material not found")
        return ItemInfo(ref, material.name, None, material.unit, Decimal(material.current_qty or 0), False)
    if ref.product_id is None:
        raise _bad("Choose a material or a product to place.")
    product = await session.get(Product, ref.product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    if ref.variant_id is not None:
        variant = await session.get(ProductVariant, ref.variant_id)
        if variant is None or variant.product_id != product.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Variant not found")
        return ItemInfo(ref, f"{product.name} — {variant.variant_name}", product.sku, "each", Decimal(variant.current_stock), True)
    has_variants = (
        await session.scalar(
            select(ProductVariant.id)
            .where(ProductVariant.product_id == product.id, ProductVariant.is_active.is_(True))
            .limit(1)
        )
    ) is not None
    if has_variants:
        raise _bad("This product has variants, which hold the stock. Place each variant instead.")
    return ItemInfo(ref, product.name, product.sku, "each", Decimal(product.current_stock), True)


async def _validate_qty(session: AsyncSession, item: ItemInfo, qty: Decimal) -> None:
    if qty <= 0:
        raise _bad("Enter a quantity above zero.")
    if item.whole_numbers:
        if qty != qty.to_integral_value():
            raise _bad("This item is counted in whole units.")
    else:
        await validate_qty_for_unit(session, qty, item.unit, "qty")


async def awaiting_ids(session: AsyncSession) -> set[int]:
    return set((await session.scalars(awaiting_ids_query())).all())


async def kept_placements(session: AsyncSession, ref: ItemRef) -> list[StockPlacement]:
    """Where the item is kept, leaving out what has been put aside for orders."""
    awaiting = await awaiting_ids(session)
    return [r for r in await item_placements(session, ref) if r.location_id not in awaiting]


async def forget_skip(session: AsyncSession, ref: ItemRef, location_id: int) -> None:
    """Drops a skipped top-up. Also called when stock is put in the location: the next time it
    runs low is a new occasion, and must be raised again."""
    await session.execute(
        delete(TopUpSkip).where(TopUpSkip.location_id == location_id, *ref.owner_filters(TopUpSkip))
    )


async def limit_for(session: AsyncSession, ref: ItemRef, location_id: int) -> StockLimit | None:
    return await session.scalar(
        select(StockLimit).where(StockLimit.location_id == location_id, *ref.owner_filters(StockLimit))
    )


async def check_room(session: AsyncSession, item: ItemInfo, location_id: int, held_after: Decimal) -> None:
    """Refuses to put more in a location than its limit for the item. If the real place can hold
    more, the limit is what's wrong, and the message says so."""
    limit = await limit_for(session, item.ref, location_id)
    if limit is None or held_after <= Decimal(limit.max_qty):
        return
    nodes = await locs.load_nodes(session)
    raise _bad(
        f"{locs.display_path(nodes, location_id)} holds at most {_fmt(Decimal(limit.max_qty))} of {item.name}. "
        "If it can fit more, change the limit first."
    )


async def item_placements(session: AsyncSession, ref: ItemRef) -> list[StockPlacement]:
    return list(
        (
            await session.scalars(
                select(StockPlacement).where(*ref.owner_filters()).order_by(StockPlacement.id)
            )
        ).all()
    )


def _placed(rows: list[StockPlacement]) -> Decimal:
    return sum((Decimal(r.qty or 0) for r in rows), ZERO)


async def _ensure_primary(session: AsyncSession, ref: ItemRef) -> None:
    """Every placed item has exactly one primary: keep the existing one, else promote the
    placement holding the most."""
    rows = await kept_placements(session, ref)
    if not rows or any(r.is_primary for r in rows):
        return
    max(rows, key=lambda r: (Decimal(r.qty or 0), -r.id)).is_primary = True


def _event(ref: ItemRef, kind: PlacementEventKind, qty: Decimal, *, from_id: int | None = None, to_id: int | None = None, reason: str | None = None) -> PlacementEvent:
    return PlacementEvent(
        **ref.event_fields(), from_location_id=from_id, to_location_id=to_id, qty=qty, kind=kind, reason=reason
    )


# --- Reading --------------------------------------------------------------------------------


@dataclass
class PlacementView:
    id: int
    location_id: int
    location_path: list[str]
    qty: Decimal
    is_primary: bool


@dataclass
class Replenishment:
    """The primary place has run out while another still holds stock: move some back."""

    to_location_id: int
    to_path: list[str]
    from_location_id: int
    from_path: list[str]
    qty: Decimal


@dataclass
class ItemStoredView:
    item: ItemInfo
    placements: list[PlacementView]
    placed: Decimal
    unassigned: Decimal
    drift: Decimal  # how much more is placed than exists; 0 when healthy
    follows_stock: bool  # exactly one placement: stock changes update it automatically
    replenish: "Replenishment | None" = None
    ask_to_put_away: bool = True  # off once someone has said not to ask about this item


async def stored_in(session: AsyncSession, ref: ItemRef) -> ItemStoredView:
    item = await resolve_item(session, ref)
    rows = await item_placements(session, ref)
    nodes = await locs.load_nodes(session)
    placed = _placed(rows)
    views = [
        PlacementView(r.id, r.location_id, locs.path_names(nodes, r.location_id), Decimal(r.qty or 0), r.is_primary)
        for r in sorted(rows, key=lambda r: (not r.is_primary, r.id))
    ]
    awaiting = await awaiting_ids(session)
    kept = [v for v in views if v.location_id not in awaiting]
    replenish = None
    primary = next((v for v in views if v.is_primary), None)
    if primary is not None and primary.qty == 0:
        fullest = max((v for v in kept if v.qty > 0), key=lambda v: v.qty, default=None)
        if fullest is not None:
            limit = await limit_for(session, ref, primary.location_id)
            qty = fullest.qty if limit is None else min(fullest.qty, Decimal(limit.max_qty))
            replenish = Replenishment(
                primary.location_id, primary.location_path, fullest.location_id, fullest.location_path, qty
            )
    return ItemStoredView(
        item=item,
        placements=views,
        placed=placed,
        unassigned=max(item.total - placed, ZERO),
        drift=max(placed - item.total, ZERO),
        follows_stock=len(kept) == 1,
        replenish=replenish,
        ask_to_put_away=await _opt_out(session, ref) is None,
    )


def _opt_out_filters(ref: ItemRef) -> tuple:
    if ref.material_id is not None:
        return (PutAwayOptOut.material_id == ref.material_id,)
    if ref.variant_id is not None:
        return (PutAwayOptOut.product_id == ref.product_id, PutAwayOptOut.variant_id == ref.variant_id)
    return (PutAwayOptOut.product_id == ref.product_id, PutAwayOptOut.variant_id.is_(None))


async def _opt_out(session: AsyncSession, ref: ItemRef) -> PutAwayOptOut | None:
    return await session.scalar(select(PutAwayOptOut).where(*_opt_out_filters(ref)).limit(1))


async def set_ask_to_put_away(session: AsyncSession, ref: ItemRef, ask: bool, *, commit: bool = True) -> None:
    """Whether to ask where this item goes after a delivery or build."""
    await resolve_item(session, ref)
    existing = await _opt_out(session, ref)
    if ask and existing is not None:
        await session.delete(existing)
    elif not ask and existing is None:
        session.add(PutAwayOptOut(**ref.event_fields()))
    await session.flush()
    if commit:
        await session.commit()


# --- Placing and moving ---------------------------------------------------------------------


async def _live_location(session: AsyncSession, location_id: int) -> Location:
    location = await locs.get_location(session, location_id)
    if location.archived_at is not None:
        raise _bad("That location is archived. Unarchive it first, or choose another.")
    return location


async def place(session: AsyncSession, ref: ItemRef, location_id: int, qty: Decimal, *, commit: bool = True) -> StockPlacement:
    """Records that ``qty`` of the item is in the location. Limited to the item's Unassigned
    quantity: you can't place stock that is already placed, or that doesn't exist."""
    item = await resolve_item(session, ref)
    await _validate_qty(session, item, qty)
    await _live_location(session, location_id)
    rows = await item_placements(session, ref)
    unassigned = item.total - _placed(rows)
    if qty > unassigned:
        raise _bad(
            f"Only {_fmt(max(unassigned, ZERO))} of {item.name} is unassigned, so you can’t place {_fmt(qty)}."
        )
    existing = next((r for r in rows if r.location_id == location_id), None)
    await check_room(session, item, location_id, qty + (Decimal(existing.qty or 0) if existing else ZERO))
    if existing is not None:
        existing.qty = Decimal(existing.qty or 0) + qty
        placement = existing
    else:
        awaiting = await awaiting_ids(session)
        first = location_id not in awaiting and all(r.location_id in awaiting for r in rows)
        placement = StockPlacement(location_id=location_id, qty=qty, is_primary=first, **ref.event_fields())
        session.add(placement)
    session.add(_event(ref, PlacementEventKind.place, qty, to_id=location_id))
    await forget_skip(session, ref, location_id)
    opted_out = await _opt_out(session, ref)
    if opted_out is not None:
        await session.delete(opted_out)
    await session.flush()
    if commit:
        await session.commit()
        await session.refresh(placement)
    return placement


def _fmt(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text


async def move_item(
    session: AsyncSession, ref: ItemRef, from_location_id: int, to_location_id: int, qty: Decimal, *, commit: bool = True
) -> None:
    """Moves part (or all) of one item's stock between two locations. The item's total never changes."""
    if from_location_id == to_location_id:
        raise _bad("Choose a different location to move it to.")
    item = await resolve_item(session, ref)
    await _validate_qty(session, item, qty)
    await _live_location(session, to_location_id)
    rows = await item_placements(session, ref)
    source = next((r for r in rows if r.location_id == from_location_id), None)
    if source is None or Decimal(source.qty or 0) < qty:
        have = Decimal(source.qty or 0) if source is not None else ZERO
        raise _bad(f"Only {_fmt(have)} of {item.name} is in that location.")
    dest = next((r for r in rows if r.location_id == to_location_id), None)
    await check_room(session, item, to_location_id, qty + (Decimal(dest.qty or 0) if dest else ZERO))

    source.qty = Decimal(source.qty) - qty
    was_primary = source.is_primary
    if dest is None:
        dest = StockPlacement(location_id=to_location_id, qty=qty, is_primary=False, **ref.event_fields())
        session.add(dest)
    else:
        dest.qty = Decimal(dest.qty or 0) + qty
    session.add(_event(ref, PlacementEventKind.move, qty, from_id=from_location_id, to_id=to_location_id))
    await forget_skip(session, ref, to_location_id)
    if source.qty == 0:
        await session.delete(source)
        # Flush the delete before promoting: the one-primary-per-item index would otherwise
        # see two primaries for an instant.
        await session.flush()
        if was_primary and to_location_id not in await awaiting_ids(session):
            dest.is_primary = True
    await session.flush()
    await _ensure_primary(session, ref)
    if commit:
        await session.commit()


# --- Picking --------------------------------------------------------------------------------


async def pick_into(
    session: AsyncSession, ref: ItemRef, from_location_id: int | None, awaiting_id: int, qty: Decimal, reason: str
) -> None:
    """Moves picked stock into Awaiting Orders (from nowhere recorded if ``from_location_id`` is
    None). Unlike move_item, an emptied primary place stays, at zero: picking the last one must not
    make the item forget where it lives. Never commits."""
    item = await resolve_item(session, ref)
    rows = await item_placements(session, ref)
    dest = next((r for r in rows if r.location_id == awaiting_id), None)
    if from_location_id is None:
        loose = max(item.total - _placed(rows), ZERO)
        if qty > loose:
            raise _bad(f"Only {_fmt(loose)} of {item.name} has no location now.", status.HTTP_409_CONFLICT)
    else:
        source = next((r for r in rows if r.location_id == from_location_id), None)
        held = Decimal(source.qty or 0) if source is not None else ZERO
        if qty > held:
            raise _bad(
                f"Only {_fmt(held)} of {item.name} is recorded there now. Enter how many you found.",
                status.HTTP_409_CONFLICT,
            )
        source.qty = held - qty
        if source.qty == 0 and not source.is_primary:
            await session.delete(source)
    if dest is None:
        session.add(StockPlacement(location_id=awaiting_id, qty=qty, is_primary=False, **ref.event_fields()))
    else:
        dest.qty = Decimal(dest.qty or 0) + qty
    kind = PlacementEventKind.place if from_location_id is None else PlacementEventKind.move
    session.add(_event(ref, kind, qty, from_id=from_location_id, to_id=awaiting_id, reason=reason))
    await session.flush()


async def put_back(
    session: AsyncSession, ref: ItemRef, to_location_id: int | None, awaiting_id: int, qty: Decimal, reason: str
) -> None:
    """Undoes pick_into. No limit check: the stock was there a moment ago. Never commits."""
    item = await resolve_item(session, ref)
    rows = await item_placements(session, ref)
    source = next((r for r in rows if r.location_id == awaiting_id), None)
    held = Decimal(source.qty or 0) if source is not None else ZERO
    if qty > held:
        raise _bad(
            f"Only {_fmt(held)} of {item.name} is still in Awaiting Orders, so this can’t be undone.",
            status.HTTP_409_CONFLICT,
        )
    source.qty = held - qty
    if source.qty == 0:
        await session.delete(source)
    if to_location_id is not None:
        await _live_location(session, to_location_id)
        dest = next((r for r in rows if r.location_id == to_location_id), None)
        if dest is None:
            session.add(StockPlacement(location_id=to_location_id, qty=qty, is_primary=False, **ref.event_fields()))
        else:
            dest.qty = Decimal(dest.qty or 0) + qty
    kind = PlacementEventKind.remove if to_location_id is None else PlacementEventKind.move
    session.add(_event(ref, kind, qty, from_id=awaiting_id, to_id=to_location_id, reason=reason))
    await session.flush()
    await _ensure_primary(session, ref)
    await session.flush()


async def empty_into(session: AsyncSession, from_location_id: int, to_location_id: int) -> int:
    """Moves everything in one location into another, merging items already there. Returns how
    many items moved. The source stays, empty."""
    if from_location_id == to_location_id:
        raise _bad("Choose a different location to move everything into.")
    await locs.get_location(session, from_location_id)
    await _live_location(session, to_location_id)
    rows = list(
        (await session.scalars(select(StockPlacement).where(StockPlacement.location_id == from_location_id))).all()
    )
    for row in rows:
        ref = ItemRef(material_id=row.material_id, product_id=row.product_id, variant_id=row.variant_id)
        qty = Decimal(row.qty or 0)
        if qty > 0:
            await move_item(session, ref, from_location_id, to_location_id, qty, commit=False)
        else:
            was_primary = row.is_primary
            await session.delete(row)
            await session.flush()
            if was_primary:
                await _ensure_primary(session, ref)
    # "Take everything out of here" includes being where new stock goes.
    await session.execute(
        update(Product).where(Product.default_location_id == from_location_id).values(default_location_id=to_location_id)
    )
    await session.commit()
    return len(rows)


async def make_primary(session: AsyncSession, placement_id: int) -> None:
    placement = await session.get(StockPlacement, placement_id)
    if placement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Placement not found")
    if placement.location_id in await awaiting_ids(session):
        raise _bad("Awaiting Orders is used first already, so it can’t be an item’s primary place.")
    ref = ItemRef(placement.material_id, placement.product_id, placement.variant_id)
    for row in await item_placements(session, ref):
        row.is_primary = False
    await session.flush()  # clears the old primary before setting the new, for the partial unique index
    placement.is_primary = True
    await session.commit()


async def reduce_placement(session: AsyncSession, placement_id: int, qty: Decimal) -> None:
    """Takes ``qty`` off a placement without moving it anywhere — the one-click fix for drift."""
    placement = await session.get(StockPlacement, placement_id)
    if placement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Placement not found")
    ref = ItemRef(placement.material_id, placement.product_id, placement.variant_id)
    item = await resolve_item(session, ref)
    await _validate_qty(session, item, qty)
    if qty > Decimal(placement.qty or 0):
        raise _bad(f"Only {_fmt(Decimal(placement.qty or 0))} is placed there.")
    placement.qty = Decimal(placement.qty) - qty
    session.add(_event(ref, PlacementEventKind.remove, qty, from_id=placement.location_id, reason="Corrected after drift"))
    was_primary = placement.is_primary
    if placement.qty == 0:
        await session.delete(placement)
    await session.flush()
    if was_primary:
        await _ensure_primary(session, ref)
    await session.commit()


async def remove_placement(session: AsyncSession, placement_id: int) -> None:
    """Un-places an item from a location: its stock goes back to Unassigned."""
    placement = await session.get(StockPlacement, placement_id)
    if placement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Placement not found")
    ref = ItemRef(placement.material_id, placement.product_id, placement.variant_id)
    session.add(_event(ref, PlacementEventKind.remove, Decimal(placement.qty or 0), from_id=placement.location_id))
    was_primary = placement.is_primary
    await session.delete(placement)
    await session.flush()
    if was_primary:
        await _ensure_primary(session, ref)
    await session.commit()


# --- A product's default location ------------------------------------------------------------


@dataclass
class VariantStored:
    variant_id: int
    variant_name: str
    # Kept only at the default, or nowhere (so stock arriving goes there).
    follows_default: bool
    stored: ItemStoredView


@dataclass
class ProductStoredView:
    default_location_id: int | None
    default_path: list[str] | None
    variants: list[VariantStored]


async def _product_and_variants(session: AsyncSession, product_id: int) -> tuple[Product, list[ProductVariant]]:
    product = await session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    variants = (
        await session.scalars(
            select(ProductVariant)
            .where(ProductVariant.product_id == product_id, ProductVariant.is_active.is_(True))
            .order_by(ProductVariant.id)
        )
    ).all()
    return product, list(variants)


def _follows(rows: list, default_id: int | None) -> bool:
    return default_id is not None and (not rows or (len(rows) == 1 and rows[0].location_id == default_id))


async def product_stored(session: AsyncSession, product_id: int) -> ProductStoredView:
    product, variants = await _product_and_variants(session, product_id)
    default_id = product.default_location_id
    out = []
    for v in variants:
        view = await stored_in(session, ItemRef(product_id=product_id, variant_id=v.id))
        out.append(VariantStored(v.id, v.variant_name, _follows(view.placements, default_id), view))
    path = locs.path_names(await locs.load_nodes(session), default_id) if default_id is not None else None
    return ProductStoredView(default_id, path, out)


async def _forget_opt_out(session: AsyncSession, ref: ItemRef) -> None:
    opted_out = await _opt_out(session, ref)
    if opted_out is not None:
        await session.delete(opted_out)


async def set_default_location(session: AsyncSession, product_id: int, location_id: int | None) -> None:
    """Chooses where a product's variants are kept. Variants with no place, or kept only at the
    previous default, go to the new one; any kept elsewhere or split are left alone. Clearing the
    default moves nothing."""
    product, variants = await _product_and_variants(session, product_id)
    if location_id is not None:
        if not variants:
            raise _bad("Only a product with variants has a default location.")
        locs.refuse_if_awaiting(await _live_location(session, location_id), "use as a default for")
    previous = product.default_location_id
    product.default_location_id = location_id
    if location_id is not None:
        for v in variants:
            ref = ItemRef(product_id=product_id, variant_id=v.id)
            rows = await kept_placements(session, ref)
            qty = Decimal(v.current_stock or 0)
            if not rows:
                if qty > 0:
                    await check_room(session, await resolve_item(session, ref), location_id, qty)
                    session.add(
                        StockPlacement(location_id=location_id, qty=qty, is_primary=True, **ref.event_fields())
                    )
                    session.add(_event(ref, PlacementEventKind.place, qty, to_id=location_id))
                    await _forget_opt_out(session, ref)
            elif previous != location_id and _follows(rows, previous):
                held = Decimal(rows[0].qty or 0)
                await check_room(session, await resolve_item(session, ref), location_id, held)
                rows[0].location_id = location_id
                if held > 0:
                    session.add(_event(ref, PlacementEventKind.move, held, from_id=previous, to_id=location_id))
    await session.commit()


async def keep_variants_at(
    session: AsyncSession, product_id: int, variant_ids: list[int], location_id: int | None
) -> None:
    """Records that all of each variant's stock is in one location, replacing wherever it was
    before. ``location_id`` None means the product's default. Totals never change."""
    product, variants = await _product_and_variants(session, product_id)
    target = location_id if location_id is not None else product.default_location_id
    if target is None:
        raise _bad("This product has no default location.")
    locs.refuse_if_awaiting(await _live_location(session, target), "keep variants in")
    by_id = {v.id: v for v in variants}
    if any(i not in by_id for i in variant_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Variant not found")
    for variant_id in variant_ids:
        ref = ItemRef(product_id=product_id, variant_id=variant_id)
        total = Decimal(by_id[variant_id].current_stock or 0)
        await check_room(session, await resolve_item(session, ref), target, total)
        rows = await kept_placements(session, ref)
        total -= _placed(await item_placements(session, ref)) - _placed(rows)  # leave what orders are waiting on
        here = next((r for r in rows if r.location_id == target), None)
        gathered = Decimal(here.qty or 0) if here is not None else ZERO
        for row in rows:
            if row is here:
                continue
            held = Decimal(row.qty or 0)
            if held > 0:
                session.add(_event(ref, PlacementEventKind.move, held, from_id=row.location_id, to_id=target))
                gathered += held
            await session.delete(row)
        # Flushed before the survivor is made primary, for the one-primary-per-item index.
        await session.flush()
        if total > gathered:
            session.add(_event(ref, PlacementEventKind.place, total - gathered, to_id=target))
        elif gathered > total:
            session.add(_event(ref, PlacementEventKind.remove, gathered - total, from_id=target))
        # An empty variant at the default needs no row: it follows the default without one.
        if total == 0 and target == product.default_location_id:
            if here is not None:
                await session.delete(here)
        elif here is not None:
            here.qty = total
            here.is_primary = True
        else:
            session.add(StockPlacement(location_id=target, qty=total, is_primary=True, **ref.event_fields()))
        await _forget_opt_out(session, ref)
        await session.flush()
    await session.commit()


# --- Whole-system views ---------------------------------------------------------------------


@dataclass
class PlaceableItem:
    ref: ItemRef
    name: str
    sku: str | None
    unit: str
    total: Decimal


async def placeable_items(session: AsyncSession) -> list[PlaceableItem]:
    """Everything that can be stored: active materials, plus finished products — each variant of
    a product that has variants, the product itself otherwise. Bundles are left out because their
    stock is derived from their components."""
    items: list[PlaceableItem] = []
    for m in (await session.scalars(select(Material).where(Material.is_active.is_(True)))).all():
        items.append(PlaceableItem(ItemRef(material_id=m.id), m.name, None, m.unit, Decimal(m.current_qty or 0)))
    variants = (
        await session.execute(
            select(ProductVariant, Product)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(ProductVariant.is_active.is_(True), Product.is_active.is_(True), Product.is_bundle.is_(False))
        )
    ).all()
    with_variants = {p.id for _, p in variants}
    for v, p in variants:
        items.append(
            PlaceableItem(
                ItemRef(product_id=p.id, variant_id=v.id), f"{p.name} — {v.variant_name}", p.sku, "each", Decimal(v.current_stock)
            )
        )
    for p in (
        await session.scalars(select(Product).where(Product.is_active.is_(True), Product.is_bundle.is_(False)))
    ).all():
        if p.id not in with_variants:
            items.append(PlaceableItem(ItemRef(product_id=p.id), p.name, p.sku, "each", Decimal(p.current_stock)))
    return items


def _key(ref: ItemRef) -> tuple:
    return (ref.material_id, ref.product_id, ref.variant_id)


@dataclass
class ItemSummary:
    ref: ItemRef
    name: str
    sku: str | None
    unit: str
    primary_path: list[str] | None
    extra_places: int
    placed: Decimal
    total: Decimal
    drift: Decimal


async def summaries(session: AsyncSession) -> dict[tuple, ItemSummary]:
    """One row per placeable item: where it is (primary location, how many others) and whether it
    has drifted. Feeds the Location column and filters on the Materials and Products lists."""
    items = {_key(i.ref): i for i in await placeable_items(session)}
    nodes = await locs.load_nodes(session)
    by_item: dict[tuple, list[StockPlacement]] = {}
    for row in (await session.scalars(select(StockPlacement))).all():
        by_item.setdefault((row.material_id, row.product_id, row.variant_id), []).append(row)
    out: dict[tuple, ItemSummary] = {}
    for key, item in items.items():
        rows = by_item.get(key, [])
        primary = next((r for r in rows if r.is_primary), rows[0] if rows else None)
        # Name somewhere the item actually is: an empty primary with stock elsewhere would send
        # someone to an empty shelf.
        holding = [r for r in rows if Decimal(r.qty or 0) > 0]
        if holding and (primary is None or Decimal(primary.qty or 0) <= 0):
            primary = max(holding, key=lambda r: (Decimal(r.qty), -r.id))
        others = len([r for r in holding if r is not primary])
        placed = _placed(rows)
        out[key] = ItemSummary(
            item.ref,
            item.name,
            item.sku,
            item.unit,
            locs.path_names(nodes, primary.location_id) if primary else None,
            others,
            placed,
            item.total,
            max(placed - item.total, ZERO),
        )
    return out


@dataclass
class LocationRow:
    node: locs.LocationNode
    own_items: int
    rolled_up_items: int
    needs_attention: bool


@dataclass
class TreeSummary:
    rows: list[LocationRow]
    unplaced_items: int
    attention_locations: int
    empty_locations: int
    total_locations: int
    placeable_items: int


async def tree_summary(session: AsyncSession) -> TreeSummary:
    nodes = await locs.load_nodes(session)
    sums = await summaries(session)
    drifting = {k for k, s in sums.items() if s.drift > 0}
    own: dict[int, int] = {}
    attention: set[int] = set()
    for row in (await session.scalars(select(StockPlacement))).all():
        own[row.location_id] = own.get(row.location_id, 0) + 1
        if (row.material_id, row.product_id, row.variant_id) in drifting:
            attention.add(row.location_id)
    # Roll counts and attention up to every ancestor, so a collapsed branch still tells you
    # what's inside it.
    rolled: dict[int, int] = {}
    attention_up: set[int] = set()
    for loc_id, count in own.items():
        for anc in locs.path_ids(nodes, loc_id):
            rolled[anc] = rolled.get(anc, 0) + count
    for loc_id in attention:
        attention_up.update(locs.path_ids(nodes, loc_id))
    rows = [
        LocationRow(n, own.get(n.id, 0), rolled.get(n.id, 0), n.id in attention_up)
        for n in sorted(nodes.values(), key=lambda n: (n.parent_id or 0, locs.sibling_key(n), n.id))
    ]
    live = [r for r in rows if not r.node.archived]
    unplaced = sum(1 for s in sums.values() if s.primary_path is None and s.total > 0)
    return TreeSummary(
        rows=rows,
        unplaced_items=unplaced,
        attention_locations=sum(1 for r in live if r.needs_attention),
        empty_locations=sum(1 for r in live if r.rolled_up_items == 0),
        total_locations=len(live),
        placeable_items=len(sums),
    )


@dataclass
class ContentRow:
    placement_id: int
    ref: ItemRef
    name: str
    sku: str | None
    unit: str
    qty: Decimal
    is_primary: bool
    drift: Decimal


@dataclass
class LocationDetail:
    node: locs.LocationNode
    path: list[tuple[int, str]]
    contents: list[ContentRow]
    children: list[LocationRow]
    history: list[PlacementEvent]
    history_count: int
    item_names: dict[tuple, str] = field(default_factory=dict)
    location_paths: dict[int, str] = field(default_factory=dict)


async def location_detail(session: AsyncSession, location_id: int, history_limit: int = 50) -> LocationDetail:
    location = await locs.get_location(session, location_id)
    nodes = await locs.load_nodes(session)
    node = nodes[location.id]
    tree = await tree_summary(session)
    items = {_key(i.ref): i for i in await placeable_items(session)}
    sums = await summaries(session)

    contents: list[ContentRow] = []
    for row in (
        await session.scalars(select(StockPlacement).where(StockPlacement.location_id == location_id))
    ).all():
        key = (row.material_id, row.product_id, row.variant_id)
        info = items.get(key)
        if info is None:  # inactive or since-bundled item that still has a placement
            try:
                resolved = await resolve_item(session, ItemRef(*key))
            except HTTPException:
                continue
            info = PlaceableItem(resolved.ref, resolved.name, resolved.sku, resolved.unit, resolved.total)
        s = sums.get(key)
        contents.append(
            ContentRow(
                row.id, info.ref, info.name, info.sku, info.unit, Decimal(row.qty or 0), row.is_primary, s.drift if s else ZERO
            )
        )
    contents.sort(key=lambda c: c.name.lower())

    history_filter = (PlacementEvent.from_location_id == location_id) | (PlacementEvent.to_location_id == location_id)
    history = list(
        (
            await session.scalars(
                select(PlacementEvent).where(history_filter).order_by(PlacementEvent.id.desc()).limit(history_limit)
            )
        ).all()
    )
    history_count = await session.scalar(select(func.count()).select_from(PlacementEvent).where(history_filter)) or 0
    detail = LocationDetail(
        node=node,
        path=[(i, nodes[i].name) for i in locs.path_ids(nodes, location_id)],
        contents=contents,
        children=[r for r in tree.rows if r.node.parent_id == location_id],
        history=history,
        history_count=history_count,
    )
    # Names for history rows: items and the locations on either end.
    for ev in history:
        key = (ev.material_id, ev.product_id, ev.variant_id)
        if key not in detail.item_names:
            info = items.get(key)
            if info is None:
                try:
                    info_name = (await resolve_item(session, ItemRef(*key))).name
                except HTTPException:
                    info_name = "Removed item"
            else:
                info_name = info.name
            detail.item_names[key] = info_name
        for lid in (ev.from_location_id, ev.to_location_id):
            if lid is not None and lid in nodes:
                detail.location_paths[lid] = locs.display_path(nodes, lid)
    return detail


async def delete_owner_placements(session: AsyncSession, ref: ItemRef) -> None:
    await session.execute(delete(PutAwayOptOut).where(*_opt_out_filters(ref)))
    await session.execute(delete(StockPlacement).where(*ref.owner_filters()))
