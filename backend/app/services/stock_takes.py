"""The stock take lifecycle: scope it, count it, approve it, resolve what's left.

Three things here are load-bearing and easy to undo by accident.

**expected_qty is a snapshot.** It records what the system believed when the take started
and is never refreshed. Comparing it against the live quantity at approval is the only way
to tell "the count was wrong" from "something moved while you were counting", and those
want opposite treatment — the first is a variance to apply, the second is two different
truths that need a human.

**A blank count is not a count of zero.** counted_qty NULL means the line was never
reached: nothing is adjusted and the item's counting clock is deliberately left alone,
because dating it would claim it had been verified.

**Allocated stock is physically absent.** Units picked for an open order are boxed and off
the shelf but still counted in current_stock until the order ships. A shelf count therefore
comes up short by exactly that much, and applying it would write off real stock that is
sitting by the door. Any short count on a line with allocations goes to manual review — not
just one below the allocated floor, which is the only case the adjustment service itself
would refuse. See approve_stock_take.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from dataclasses import replace

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import async_session_factory
from app.models.material import LegacyMaterialCategory, Material, MaterialAdjustment, MaterialAdjustmentMode
from app.models.location import StockPlacement
from app.models.material_category import MaterialCategory
from app.models.product import Personalisation, Product
from app.models.product_category import ProductCategory
from app.models.product_stock_event import ProductStockEvent
from app.models.purchase import MaterialPurchase, MaterialPurchaseReceipt
from app.models.stock_adjustment import StockAdjustment, StockAdjustmentMode
from app.models.stock_take import StockTake, StockTakeLine, StockTakeLineStatus, StockTakeStatus
from app.models.variant import ProductVariant
from app.schemas.stock_take import ScopeItemRead, ScopePreview, ScopeWarning, StockTakeScope
from app.services import abc
from app.services import locations as locs
from app.services import stock_take_locations as place_counts
from app.services.costing import create_adjustment
from app.services.platforms.base import ensure_utc
from app.services.stock_adjustments import create_stock_adjustment

_REASON = "Stock take #{take_id}"


@dataclass(frozen=True)
class _Candidate:
    """One row that holds stock and could be counted."""

    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    unit: str
    expected_qty: Decimal
    allocated_qty: Decimal | None
    # When this row was last counted, or None if it never has been. Read here rather than
    # looked up again later so the unmoved check costs no extra queries.
    last_stock_take_at: datetime | None = None
    # By-location takes: the place this line is about, and its path as it reads now.
    location_id: int | None = None
    location_label: str | None = None

    @property
    def key(self) -> tuple:
        """The item, whichever place it is counted in: what scope filters and warnings match on."""
        return (self.material_id, self.product_id, self.variant_id)


async def _material_candidates(session: AsyncSession, scope: StockTakeScope, due_keys: set | None) -> list[_Candidate]:
    query = select(Material).where(Material.is_active.is_(True)).order_by(Material.name)
    if scope.material_category_ids:
        query = query.where(Material.category_id.in_(scope.material_category_ids))
    out = []
    for m in (await session.execute(query)).scalars():
        if due_keys is not None and (m.id, None, None) not in due_keys:
            continue
        out.append(
            _Candidate(
                material_id=m.id,
                product_id=None,
                variant_id=None,
                name=m.name,
                unit=m.unit,
                expected_qty=Decimal(m.current_qty),
                allocated_qty=None,
                last_stock_take_at=m.last_stock_take_at,
            )
        )
    return out


async def _product_candidates(session: AsyncSession, scope: StockTakeScope, due_keys: set | None) -> list[_Candidate]:
    """Products contribute their active variants when they have any, themselves otherwise.

    Two kinds contribute nothing. Bundles hold no quantity of their own — theirs is derived
    from their components, so there is no row to count and nothing an adjustment could
    write to. Made-to-order products are built against an order and never held, so a count
    line for one asks somebody to go and count a shelf that does not exist.
    """
    query = (
        select(Product)
        .where(
            Product.is_active.is_(True),
            Product.is_bundle.is_(False),
            Product.personalisation != Personalisation.required,
        )
        .order_by(Product.name)
    )
    if scope.product_category_ids:
        query = query.where(Product.product_category_id.in_(scope.product_category_ids))
    products = list((await session.execute(query)).scalars())
    if not products:
        return []

    variants_by_product: dict[int, list[ProductVariant]] = {}
    rows = (
        await session.execute(
            select(ProductVariant).where(
                ProductVariant.is_active.is_(True),
                ProductVariant.product_id.in_([p.id for p in products]),
            )
        )
    ).scalars()
    for v in rows:
        variants_by_product.setdefault(v.product_id, []).append(v)

    out = []
    for p in products:
        variants = sorted(variants_by_product.get(p.id, []), key=lambda v: v.variant_name)
        owners = (
            [
                (v.id, f"{p.name} ({v.variant_name})", v.current_stock, v.allocated_qty, v.last_stock_take_at)
                for v in variants
            ]
            if variants
            else [(None, p.name, p.current_stock, p.allocated_qty, p.last_stock_take_at)]
        )
        for variant_id, name, current_stock, allocated, last_take_at in owners:
            if due_keys is not None and (None, p.id, variant_id) not in due_keys:
                continue
            out.append(
                _Candidate(
                    material_id=None,
                    product_id=p.id,
                    variant_id=variant_id,
                    name=name,
                    unit="each",
                    expected_qty=Decimal(current_stock),
                    allocated_qty=Decimal(allocated),
                    last_stock_take_at=last_take_at,
                )
            )
    return out


async def resolve_candidates(session: AsyncSession, scope: StockTakeScope) -> list[_Candidate]:
    if not scope.include_materials and not scope.include_products:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Choose materials, finished stock, or both",
        )
    # Resolved once up front rather than per item: compute_due_for_count already loads the
    # classification rules in one go, and asking per candidate would undo that.
    due_keys = None
    if scope.overdue_only:
        due_keys = {
            (d.material_id, d.product_id, d.variant_id) for d in await abc.compute_due_for_count(session)
        }

    candidates: list[_Candidate] = []
    if scope.include_materials:
        candidates += await _material_candidates(session, scope, due_keys)
    if scope.include_products:
        candidates += await _product_candidates(session, scope, due_keys)
    if scope.selected_items is not None:
        picked = {(i.material_id, i.product_id, i.variant_id) for i in scope.selected_items}
        candidates = [c for c in candidates if c.key in picked]
    if scope.location_id is not None:
        candidates = await _by_location(session, scope.location_id, candidates)
    return candidates


async def _by_location(session: AsyncSession, location_id: int, items: list[_Candidate]) -> list[_Candidate]:
    """Narrows item candidates to what is placed in the location or inside it, one per place.

    The same filters (categories, due, hand-picked) decide which items are eligible; this only
    swaps "the item" for "the item in each place it is kept", expecting what that place holds.
    """
    location = await locs.get_location(session, location_id)
    if location.archived_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That location is archived")
    nodes = await locs.load_nodes(session)
    in_scope = {location_id} | locs.descendant_ids(nodes, location_id)
    by_key = {c.key: c for c in items}
    rows = (await session.scalars(select(StockPlacement).where(StockPlacement.location_id.in_(in_scope)))).all()
    out = []
    for row in rows:
        item = by_key.get((row.material_id, row.product_id, row.variant_id))
        if item is not None:
            out.append(
                replace(
                    item,
                    expected_qty=Decimal(row.qty or 0),
                    location_id=row.location_id,
                    location_label=locs.display_path(nodes, row.location_id),
                )
            )
    return out


async def list_scope_items(session: AsyncSession, scope: StockTakeScope) -> list[ScopeItemRead]:
    """Every row the scope's filters match (ignoring any existing selection), with when each
    was last counted and whether it is due — what the "Select items" picker shows."""
    filters = scope.model_copy(update={"selected_items": None})
    candidates = await resolve_candidates(session, filters)
    due_keys = {(d.material_id, d.product_id, d.variant_id) for d in await abc.compute_due_for_count(session)}

    material_ids = [c.material_id for c in candidates if c.material_id is not None]
    product_ids = [c.product_id for c in candidates if c.product_id is not None]
    materials = (
        {m.id: m for m in (await session.execute(select(Material).where(Material.id.in_(material_ids)))).scalars()}
        if material_ids
        else {}
    )
    products = (
        {
            p.id: p
            for p in (
                await session.execute(
                    select(Product).options(selectinload(Product.product_category)).where(Product.id.in_(product_ids))
                )
            ).scalars()
        }
        if product_ids
        else {}
    )
    out = []
    seen: set[tuple] = set()
    for c in candidates:
        if c.key in seen:  # a by-location scope lists an item once however many places hold it
            continue
        seen.add(c.key)
        if c.material_id is not None:
            section, group = "Materials", materials[c.material_id].category_name or ""
        else:
            section, group = "Products", products[c.product_id].product_category_name or ""
        out.append(
            ScopeItemRead(
                material_id=c.material_id,
                product_id=c.product_id,
                variant_id=c.variant_id,
                name=c.name,
                section=section,
                group=group,
                last_stock_take_at=c.last_stock_take_at,
                is_due=c.key in due_keys,
            )
        )
    return out


async def describe_scope(session: AsyncSession, scope: StockTakeScope) -> str:
    """A sentence for the log, rendered now rather than recomputed later.

    The inputs behind it can be renamed, merged or deleted afterwards; what was counted
    at the time can't change.
    """
    parts = []
    if scope.include_materials:
        if scope.material_category_ids:
            # Resolved to names for the same reason product categories are: the sentence is the
            # log, and an id in it stops meaning anything the moment the row is renamed.
            names = (
                await session.execute(
                    select(MaterialCategory.name).where(MaterialCategory.id.in_(scope.material_category_ids))
                )
            ).scalars()
            listed = ", ".join(sorted(names))
            parts.append(f"materials in {listed}" if listed else "materials in a since-deleted category")
        else:
            parts.append("all materials")
    if scope.include_products:
        if scope.product_category_ids:
            names = (
                await session.execute(select(ProductCategory.name).where(ProductCategory.id.in_(scope.product_category_ids)))
            ).scalars()
            listed = ", ".join(sorted(names))
            parts.append(f"products of type {listed}" if listed else "products of a since-deleted type")
        else:
            parts.append("all finished stock")
    description = " and ".join(parts) if parts else "nothing"
    if scope.overdue_only:
        description += ", due for counting only"
    if scope.selected_items is not None:
        n = len(scope.selected_items)
        description += f", {n} hand-picked item{'s' if n != 1 else ''}"
    if scope.location_id is not None:
        nodes = await locs.load_nodes(session)
        if scope.location_id in nodes:
            description += f", in {locs.display_path(nodes, scope.location_id)}"
    return description[0].upper() + description[1:]


async def _open_take_warnings(session: AsyncSession, candidates: list[_Candidate]) -> list[ScopeWarning]:
    """Which candidates are already on another open take.

    A soft lock: reported so the user knows, never enforced. Counting one item on two takes
    is odd but legitimate, and blocking it would strand someone behind a take they forgot
    to close.
    """
    if not candidates:
        return []
    rows = (
        await session.execute(
            select(StockTakeLine, StockTake)
            .join(StockTake, StockTakeLine.stock_take_id == StockTake.id)
            .where(StockTake.status == StockTakeStatus.open)
        )
    ).all()
    by_key = {c.key: c for c in candidates}
    warnings = []
    for line, take in rows:
        candidate = by_key.get((line.material_id, line.product_id, line.variant_id))
        if candidate is not None:
            warnings.append(
                ScopeWarning(
                    name=candidate.name,
                    other_stock_take_id=take.id,
                    other_started_at=take.started_at,
                )
            )
    return warnings


async def resolve_unmoved(session: AsyncSession, candidates: list[_Candidate]) -> dict[tuple, datetime]:
    """For each candidate, the date it was last counted — but only if nothing has moved it since.

    An item the ledgers have nothing to say about since its last count should already be
    sitting at the figure on the sheet, so checking it is a quick confirmation rather than
    a real count. That is worth marking, because a sheet where every line looks equally
    demanding is a sheet people rush.

    What counts as movement is deliberately every ledger row, not a net change in quantity:
    two movements that cancel out leave the number looking untouched while the shelf has
    been opened twice, and that is not low risk.

        Materials   adjustments (which is also how builds, kitting, returns and
                    replacements record their consumption) and purchase receipts
        Products    the stock event ledger, which already unifies builds, order
                    fulfilment, adjustments and replacement parcels

    "Set" adjustments are excluded on both sides because a set *is* a count — it restarts
    the item's counting clock (services/costing.py, services/stock_adjustments.py), so the
    date and the quantity it left behind already agree. Counting it as movement would make
    every freshly counted item look like it had moved a moment later.

    An item that has never been counted gets nothing back: there is no date to be unmoved
    since, and an item nobody has ever verified is the opposite of low risk however quiet
    its ledger.

    Four grouped queries for the whole sheet rather than a lookup per line — a take can
    carry a couple of hundred candidates.
    """
    dated = {c.key: ensure_utc(c.last_stock_take_at) for c in candidates if c.last_stock_take_at is not None}
    if not dated:
        return {}

    material_ids = [key[0] for key in dated if key[0] is not None]
    product_ids = [key[1] for key in dated if key[1] is not None]
    # Latest movement per row. Absent means nothing has ever touched it.
    moved_at: dict[tuple, datetime] = {}

    def _note(key: tuple, at: datetime | None) -> None:
        at = ensure_utc(at)
        if at is None:
            return
        current = moved_at.get(key)
        if current is None or at > current:
            moved_at[key] = at

    if material_ids:
        rows = await session.execute(
            select(MaterialAdjustment.material_id, func.max(MaterialAdjustment.created_at))
            .where(
                MaterialAdjustment.material_id.in_(material_ids),
                MaterialAdjustment.mode != MaterialAdjustmentMode.set,
            )
            .group_by(MaterialAdjustment.material_id)
        )
        for material_id, at in rows:
            _note((material_id, None, None), at)

        rows = await session.execute(
            select(MaterialPurchase.material_id, func.max(MaterialPurchaseReceipt.received_at))
            .join(MaterialPurchaseReceipt, MaterialPurchaseReceipt.purchase_line_id == MaterialPurchase.id)
            .where(MaterialPurchase.material_id.in_(material_ids))
            .group_by(MaterialPurchase.material_id)
        )
        for material_id, at in rows:
            _note((material_id, None, None), at)

    if product_ids:
        rows = await session.execute(
            select(
                ProductStockEvent.product_id,
                ProductStockEvent.variant_id,
                func.max(ProductStockEvent.created_at),
            )
            .outerjoin(StockAdjustment, StockAdjustment.id == ProductStockEvent.source_adjustment_id)
            .where(
                ProductStockEvent.product_id.in_(product_ids),
                or_(
                    ProductStockEvent.source_adjustment_id.is_(None),
                    StockAdjustment.mode != StockAdjustmentMode.set,
                ),
            )
            .group_by(ProductStockEvent.product_id, ProductStockEvent.variant_id)
        )
        for product_id, variant_id, at in rows:
            _note((None, product_id, variant_id), at)

    # Strictly after: a first delivery stamps the count date with the receipt's own time
    # (services/purchase_receipts.py), and that delivery is the count, not a movement past it.
    return {
        key: last_at
        for key, last_at in dated.items()
        if last_at is not None and not (moved_at.get(key) is not None and moved_at[key] > last_at)
    }


async def preview_scope(session: AsyncSession, scope: StockTakeScope) -> ScopePreview:
    candidates = await resolve_candidates(session, scope)
    return ScopePreview(
        candidate_count=len(candidates),
        material_count=sum(1 for c in candidates if c.material_id is not None),
        product_count=sum(1 for c in candidates if c.product_id is not None),
        scope_description=await describe_scope(session, scope),
        warnings=await _open_take_warnings(session, candidates),
    )


async def create_stock_take(session: AsyncSession, scope: StockTakeScope) -> tuple[StockTake, list[ScopeWarning]]:
    candidates = await resolve_candidates(session, scope)
    # A place with nothing recorded in it can still be counted: that is how stock found there is
    # entered. An item-scope take with nothing in it is just a mistake.
    if not candidates and scope.location_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nothing to count: no items match that scope",
        )

    description = await describe_scope(session, scope)
    # A *partial* overlap with another open take is legitimate and only warns (below). An
    # open take whose scope renders identically is almost always a double-fire of the
    # start flow — on 2026-09-02 two takes with the same scope were created six seconds
    # apart, and the duplicate could only be cleared by hand. Refuse it and point at the
    # take already open; a deliberate re-count means closing or narrowing that one first.
    # A hand-picked scope renders as a count, so two different picks of the same size would
    # look identical; there the open-take warning in the preview is the only guard.
    duplicate = None
    if scope.selected_items is None:
        duplicate = (
            await session.execute(
                select(StockTake)
                .where(StockTake.status == StockTakeStatus.open)
                .where(StockTake.scope_description == description)
                .order_by(StockTake.id)
            )
        ).scalars().first()
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Stock take #{duplicate.id} is already open on exactly this scope "
                f"({description}). Approve or abandon it before starting another, or "
                "change the scope."
            ),
        )

    warnings = await _open_take_warnings(session, candidates)

    take = StockTake(
        status=StockTakeStatus.open,
        includes_materials=scope.include_materials,
        includes_products=scope.include_products,
        overdue_only=scope.overdue_only,
        location_id=scope.location_id,
        scope_description=description,
    )
    session.add(take)
    await session.flush()

    unmoved = await resolve_unmoved(session, candidates)
    for c in candidates:
        session.add(
            StockTakeLine(
                stock_take_id=take.id,
                material_id=c.material_id,
                product_id=c.product_id,
                variant_id=c.variant_id,
                expected_qty=c.expected_qty,
                allocated_qty_at_start=c.allocated_qty,
                unmoved_since=unmoved.get(c.key),
                location_id=c.location_id,
                location_label=c.location_label,
                status=StockTakeLineStatus.pending,
            )
        )
    await session.commit()
    await session.refresh(take)
    return take, warnings


async def get_take_or_404(session: AsyncSession, stock_take_id: int) -> StockTake:
    take = await session.get(StockTake, stock_take_id)
    if take is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stock take not found")
    return take


async def _get_line_or_404(session: AsyncSession, stock_take_id: int, line_id: int) -> StockTakeLine:
    line = await session.get(StockTakeLine, line_id)
    if line is None or line.stock_take_id != stock_take_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stock take line not found")
    return line


def _apply_count(line: StockTakeLine, counted_qty: Decimal | None, notes: str | None) -> None:
    line.counted_qty = counted_qty
    line.notes = notes
    # Only the two live states are touched here. A line already applied or resolved keeps
    # its outcome — re-entering a count on a finished line is a resolve, not an edit.
    if line.status in (StockTakeLineStatus.pending, StockTakeLineStatus.counted):
        line.status = StockTakeLineStatus.counted if counted_qty is not None else StockTakeLineStatus.pending


async def set_line_count(
    session: AsyncSession, stock_take_id: int, line_id: int, counted_qty: Decimal | None, notes: str | None
) -> StockTakeLine:
    take = await get_take_or_404(session, stock_take_id)
    if take.status is StockTakeStatus.closed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This stock take is closed")
    line = await _get_line_or_404(session, stock_take_id, line_id)
    await _validate_count(session, line, counted_qty)
    _apply_count(line, counted_qty, notes)
    await session.commit()
    await session.refresh(line)
    return line


async def set_line_counts(session: AsyncSession, stock_take_id: int, entries) -> int:
    """Bulk count entry — what the count sheet's Save and the confirmed CSV import both use."""
    take = await get_take_or_404(session, stock_take_id)
    if take.status is StockTakeStatus.closed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This stock take is closed")
    lines = {
        line.id: line
        for line in (
            await session.execute(select(StockTakeLine).where(StockTakeLine.stock_take_id == stock_take_id))
        ).scalars()
    }
    changed = 0
    for entry in entries:
        line = lines.get(entry.line_id)
        if line is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Line {entry.line_id} is not on this stock take"
            )
        await _validate_count(session, line, entry.counted_qty)
        _apply_count(line, entry.counted_qty, entry.notes)
        changed += 1
    await session.commit()
    return changed


async def _validate_count(session: AsyncSession, line: StockTakeLine, counted_qty: Decimal | None) -> None:
    """Reject a count the units can't express, before it reaches the sheet.

    Reuses validate_qty_for_unit so a material measured in `each` refuses 2.5 here for the
    same reason and with the same message it would anywhere else. Products are always whole
    units.
    """
    if counted_qty is None:
        return
    if line.material_id is not None:
        from app.services.validation import validate_qty_for_unit

        material = await session.get(Material, line.material_id)
        if material is not None:
            await validate_qty_for_unit(session, counted_qty, material.unit, "counted_qty")
    elif counted_qty != counted_qty.to_integral_value():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Counted quantity must be a whole number for finished stock",
        )


def _qty(value: Decimal) -> str:
    """A quantity as someone would write it: 10 rather than 10.0000, 2.5 rather than 2.5000.

    Decimal keeps the scale it was stored with, and format spec "g" preserves it too, so
    these reasons otherwise read "counted 5.0000 against 10.0000 expected" in a sentence
    meant for a person.
    """
    normalized = value.normalize()
    # normalize() turns 10 into 1E+1, which is worse than what it fixed.
    return f"{normalized:f}" if normalized == normalized.to_integral_value() else str(normalized)


@dataclass
class _LineOutcome:
    status: StockTakeLineStatus
    conflict_reason: str | None = None
    system_qty: Decimal | None = None


async def _current_qty_and_allocated(
    session: AsyncSession, line: StockTakeLine
) -> tuple[Decimal, Decimal, object]:
    if line.material_id is not None:
        material = await session.get(Material, line.material_id)
        if material is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Material no longer exists")
        return Decimal(material.current_qty), Decimal(0), material
    owner = (
        await session.get(ProductVariant, line.variant_id)
        if line.variant_id is not None
        else await session.get(Product, line.product_id)
    )
    if owner is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product no longer exists")
    return Decimal(owner.current_stock), Decimal(owner.allocated_qty), owner


def _decide(line: StockTakeLine, current_qty: Decimal, allocated: Decimal) -> _LineOutcome:
    """What should happen to this line, decided before anything is written.

    Deciding in Python first is not only clearer — it is what keeps the adjustment service
    from ever refusing. A refusal rolls back inside the service and leaves the session
    unusable (docs/backlog.md), so the cheapest defence is to not provoke one.
    """
    if line.counted_qty is None:
        return _LineOutcome(StockTakeLineStatus.skipped)

    counted = Decimal(line.counted_qty)
    expected = Decimal(line.expected_qty)

    # Movement first: it is the more specific fact when a line both moved and has
    # allocations, and it is the one the reviewer can act on.
    if current_qty != expected:
        return _LineOutcome(
            StockTakeLineStatus.conflict,
            f"Stock moved since this take started: was {_qty(expected)}, now {_qty(current_qty)}",
            current_qty,
        )

    # The case that would otherwise apply cleanly and destroy stock: counting only the
    # loose units on a line with allocations lands at or above the floor the adjustment
    # service checks, so nothing refuses it and the boxed units are written off.
    if allocated > 0 and counted < expected:
        units = "unit is" if allocated == 1 else "units are"
        return _LineOutcome(
            StockTakeLineStatus.conflict,
            f"{_qty(allocated)} {units} allocated to open orders and may be picked and boxed "
            f"rather than on the shelf: counted {_qty(counted)} against {_qty(expected)} expected",
            current_qty,
        )

    return _LineOutcome(StockTakeLineStatus.applied)


async def _apply_line(session: AsyncSession, line: StockTakeLine, take_id: int) -> None:
    """Commit one counted line through the existing set-adjustment services.

    mode=set because that is what a physical count is, and it carries the counted total
    into target_qty for the history. A count confirming the existing quantity still writes
    a zero-delta row — the adjustment models allow that case deliberately — so the stock
    history says "counted and confirmed on this date" rather than leaving a silent gap.

    Phase A.1 already made a set adjustment stamp last_stock_take_at, so that happens
    inside these calls; only last_stock_take_id is left to attribute it to this take.
    """
    counted = Decimal(line.counted_qty)
    reason = _REASON.format(take_id=take_id)
    if line.material_id is not None:
        material = await create_adjustment(session, line.material_id, MaterialAdjustmentMode.set, counted, reason)
        # create_adjustment returns the material, not the adjustment it wrote, so the row
        # is found by being the newest for this material — safe because it has just
        # committed inside its own session and nothing else writes here concurrently.
        line.material_adjustment_id = await _latest_material_adjustment_id(session, line.material_id)
        material.last_stock_take_id = take_id
    else:
        adjustment = await create_stock_adjustment(
            session, line.product_id, line.variant_id, StockAdjustmentMode.set, int(counted), reason
        )
        line.stock_adjustment_id = adjustment.id
        owner = (
            await session.get(ProductVariant, line.variant_id)
            if line.variant_id is not None
            else await session.get(Product, line.product_id)
        )
        owner.last_stock_take_id = take_id


async def _latest_material_adjustment_id(session: AsyncSession, material_id: int) -> int | None:
    from app.models.material import MaterialAdjustment

    return (
        await session.execute(
            select(MaterialAdjustment.id)
            .where(MaterialAdjustment.material_id == material_id)
            .order_by(MaterialAdjustment.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


@dataclass(frozen=True)
class ApproveCounts:
    """What approve did. The router pairs this with a freshly-read take for the response —
    the service deliberately doesn't build the read shape, since it has been writing
    through other sessions and its own copy of the take is stale by definition."""

    applied: int
    conflicts: int
    skipped: int


async def approve_stock_take(session: AsyncSession, stock_take_id: int) -> ApproveCounts:
    """Apply every counted line that can be applied, flag the rest, and close the take.

    **One fresh session per line.** Both adjustment services commit internally, and a
    refusal inside one rolls back and leaves that session permanently unusable — every
    later statement on it raises MissingGreenlet, including a bare SELECT, and rolling back
    from outside does not recover it (docs/backlog.md). A single-session loop that caught a
    refusal would therefore die on the *next* line rather than the guilty one. Giving each
    line its own short session from async_session_factory means a poisoned session is
    discarded with its own iteration and cannot reach anything else. Sessions never overlap,
    so SQLite's single-writer rule is satisfied too.

    Idempotent: lines already applied or resolved are skipped, so an approval interrupted
    part-way is fixed by running it again.
    """
    take = await get_take_or_404(session, stock_take_id)
    line_ids = list(
        (
            await session.execute(
                select(StockTakeLine.id)
                .where(StockTakeLine.stock_take_id == stock_take_id)
                .order_by(StockTakeLine.id)
            )
        ).scalars()
    )
    was_closed = take.status is StockTakeStatus.closed

    applied = conflicts = skipped = 0
    for line_id in line_ids:
        outcome = await _approve_one_line(line_id, stock_take_id)
        if outcome is StockTakeLineStatus.applied:
            applied += 1
        elif outcome is StockTakeLineStatus.conflict:
            conflicts += 1
        elif outcome is StockTakeLineStatus.skipped:
            skipped += 1

    if not was_closed:
        # Closing is unconditional: unresolved lines carry forward as standing variances
        # rather than holding the take open. They stay visible in their own view.
        take.status = StockTakeStatus.closed
        take.closed_at = datetime.now(timezone.utc)
        await session.commit()

    return ApproveCounts(applied=applied, conflicts=conflicts, skipped=skipped)


async def _approve_one_line(line_id: int, take_id: int) -> StockTakeLineStatus | None:
    """Decide and apply a single line inside its own session. Returns what it became."""
    async with async_session_factory() as line_session:
        line = await line_session.get(StockTakeLine, line_id)
        if line is None:
            return None
        # Already finished — idempotency, so re-running approve is safe.
        if line.status in (
            StockTakeLineStatus.applied,
            StockTakeLineStatus.accepted_system,
            StockTakeLineStatus.conflict,
            StockTakeLineStatus.skipped,
        ):
            return None

        if line.location_id is not None:
            return await _approve_location_line(line_session, line, take_id)

        current_qty, allocated, _owner = await _current_qty_and_allocated(line_session, line)
        outcome = _decide(line, current_qty, allocated)

        if outcome.status is not StockTakeLineStatus.applied:
            line.status = outcome.status
            line.conflict_reason = outcome.conflict_reason
            line.system_qty_at_approval = outcome.system_qty
            await line_session.commit()
            return outcome.status

        # Status written before the service call so the one commit inside it carries both.
        line.status = StockTakeLineStatus.applied
        try:
            await _apply_line(line_session, line, take_id)
            await line_session.commit()
            return StockTakeLineStatus.applied
        except HTTPException as exc:
            # Should be unreachable — _decide pre-checks everything the services refuse —
            # so getting here means something changed underneath us between check and
            # write. This session is now unusable; record the outcome from a clean one.
            await _record_conflict_in_new_session(line_id, str(exc.detail), current_qty)
            return StockTakeLineStatus.conflict


async def _approve_location_line(session: AsyncSession, line: StockTakeLine, take_id: int) -> StockTakeLineStatus:
    """A by-location line: judged against its own place, applied as a delta (stock_take_locations)."""
    if line.counted_qty is None:
        line.status = StockTakeLineStatus.skipped
        await session.commit()
        return StockTakeLineStatus.skipped
    line_id = line.id
    line.status = StockTakeLineStatus.applied
    line.conflict_reason = None
    try:
        reason = await place_counts.apply_location_line(session, line, take_id)
        if reason is None:
            await session.commit()
            return StockTakeLineStatus.applied
        line.status = StockTakeLineStatus.conflict
        line.conflict_reason = reason
        await session.commit()
        return StockTakeLineStatus.conflict
    except HTTPException as exc:
        # Pre-checked by the plan, so this means something changed in between. The session is
        # unusable; record the outcome from a clean one.
        reason = str(exc.detail)
    await _record_conflict_in_new_session(line_id, reason, Decimal(0))
    return StockTakeLineStatus.conflict


async def _record_conflict_in_new_session(line_id: int, reason: str, system_qty: Decimal) -> None:
    async with async_session_factory() as session:
        line = await session.get(StockTakeLine, line_id)
        if line is None:
            return
        line.status = StockTakeLineStatus.conflict
        line.conflict_reason = reason
        line.system_qty_at_approval = system_qty
        await session.commit()


async def resolve_line(
    session: AsyncSession, stock_take_id: int, line_id: int, action: str
) -> StockTakeLine:
    """Settle a flagged line. Works whether its take is still open or long closed.

    `reset` differs by state on purpose: on an open take the line goes back to pending and
    can be re-entered, but a closed take has no sheet to re-enter it in, so it becomes
    skipped — the item keeps its old count date and stays due, which is exactly "leave it,
    I'll catch it next time".
    """
    take = await get_take_or_404(session, stock_take_id)
    line = await _get_line_or_404(session, stock_take_id, line_id)

    if action == "accept_system":
        line.counted_qty = None
        line.status = StockTakeLineStatus.accepted_system
        line.resolved_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(line)
        return line

    if action == "reset":
        line.counted_qty = None
        line.conflict_reason = None
        line.system_qty_at_approval = None
        line.status = (
            StockTakeLineStatus.pending
            if take.status is StockTakeStatus.open
            else StockTakeLineStatus.skipped
        )
        line.resolved_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(line)
        return line

    if action != "accept_counted":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown action '{action}'")

    if line.counted_qty is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="There is no counted value to accept: re-count this line instead",
        )

    # Its own session for the same reason approve uses one per line: this call can refuse
    # (the allocated floor is re-checked live and may have moved again), and a refusal
    # would poison whichever session it ran in.
    detail = await _accept_counted_in_new_session(line_id, stock_take_id)
    if detail is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
    await session.refresh(line)
    return line


async def _accept_counted_in_new_session(line_id: int, take_id: int) -> str | None:
    """Apply a flagged line's counted value. Returns an error message, or None on success."""
    async with async_session_factory() as line_session:
        line = await line_session.get(StockTakeLine, line_id)
        if line is None:
            return "Stock take line not found"
        line.status = StockTakeLineStatus.applied
        line.conflict_reason = None
        line.resolved_at = datetime.now(timezone.utc)
        try:
            if line.location_id is not None:
                # What the place held has moved on since the take started, so count against now.
                await place_counts.rebaseline(line_session, line)
                reason = await place_counts.apply_location_line(line_session, line, take_id)
                if reason is not None:
                    await line_session.rollback()
                    return reason
            else:
                await _apply_line(line_session, line, take_id)
            await line_session.commit()
            return None
        except HTTPException as exc:
            return str(exc.detail)


async def unresolved_variances(session: AsyncSession) -> list[tuple[StockTakeLine, StockTake]]:
    """Flagged lines whose take has closed — variances still standing.

    Scoped to closed takes because a flagged line on an open take is just part of that
    take's review; it only becomes a standing variance once the take is done with.
    """
    return list(
        (
            await session.execute(
                select(StockTakeLine, StockTake)
                .join(StockTake, StockTakeLine.stock_take_id == StockTake.id)
                .where(
                    StockTakeLine.status == StockTakeLineStatus.conflict,
                    StockTake.status == StockTakeStatus.closed,
                )
                .order_by(StockTakeLine.id)
            )
        ).all()
    )


async def delete_stock_take(session: AsyncSession, stock_take_id: int) -> None:
    """Abandon an open take. Closed ones are a record and stay put."""
    take = await get_take_or_404(session, stock_take_id)
    if take.status is StockTakeStatus.closed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A closed stock take is a record of what happened and can't be deleted",
        )
    await session.delete(take)
    await session.commit()


def line_display_name(line: StockTakeLine, materials: dict, products: dict, variants: dict) -> tuple[str, str]:
    """(name, unit) for a line, from pre-built lookups so a list doesn't go N+1."""
    if line.material_id is not None:
        material = materials.get(line.material_id)
        return (material.name if material else "(deleted material)", material.unit if material else "")
    product = products.get(line.product_id)
    base = product.name if product else "(deleted product)"
    if line.variant_id is not None:
        variant = variants.get(line.variant_id)
        return (f"{base} ({variant.variant_name})" if variant else f"{base} (deleted variant)", "each")
    return (base, "each")



# Sorts after every real name. Used for the ungrouped tail — a material with no type, a
# product with no category — which belongs at the end of its section rather than at the top
# under an empty heading.
_LAST = "\uffff"

# Where a material with no category row at all falls. Only reachable for rows written
# before categories became a table, and for the test suite, which builds its schema with
# create_all rather than running migrations — see Material.category_name.
_LEGACY_ORDER = {category.value: i for i, category in enumerate(LegacyMaterialCategory)}


def _material_category_sort(material) -> tuple[int, str]:
    """Where a material's category sits in the walk.

    Reads `material_categories.sort_order`, which exists because the original order —
    filament first, other last — was a deliberate frequency ordering rather than
    alphabetical, and is reorderable under Settings. The count sheet honours it so the
    sheet someone prints matches the materials list they just came from; sorting these
    alphabetically here would have quietly disagreed with both.

    Ties break on name, matching MaterialCategory.sort_order's own note that nothing in the
    schema stops two rows sharing a value.
    """
    if material is None:
        return (len(_LEGACY_ORDER) + 1, "")
    if material.category_ref is not None:
        return (material.category_ref.sort_order, material.category_ref.name.lower())
    legacy = material.category.value if material.category is not None else None
    return (_LEGACY_ORDER.get(legacy, len(_LEGACY_ORDER)), (legacy or "").lower())


async def line_unit_costs(
    session: AsyncSession, lines: list[StockTakeLine], materials: dict, products: dict, variants: dict
) -> dict[int, Decimal | None]:
    """What one unit of each line costs today, keyed by line id — the basis for putting a
    money figure on a variance.

    Materials use their average unit cost. Finished stock uses its running average build
    cost once a build has blended one in (the same figure order COGS reads), and otherwise
    the BOM as written: a variant's resolved BOM, a plain product's base BOM, both priced
    at current material cost. None means there is no
    figure to give: a product or variant with no BOM, which is "cost not tracked" rather
    than free.
    """
    # Local import: buildability pulls in the schemas, which this module otherwise avoids.
    from app.services import buildability

    base_costs = await buildability.get_cost_per_unit_by_product(session)

    variant_costs: dict[int, Decimal] = {}
    boms_by_product = {
        product_id: await buildability.get_resolved_variant_boms_by_variant(session, product_id)
        for product_id in {v.product_id for v in variants.values()}
    }
    bom_material_ids = {
        bom_line.material_id
        for boms in boms_by_product.values()
        for bom in boms.values()
        for bom_line in bom
    }
    bom_materials = (
        {
            m.id: m
            for m in (await session.execute(select(Material).where(Material.id.in_(bom_material_ids)))).scalars()
        }
        if bom_material_ids
        else {}
    )
    for boms in boms_by_product.values():
        for variant_id, bom in boms.items():
            variant_costs[variant_id] = sum(
                (Decimal(bom_materials[bl.material_id].avg_unit_cost) * bl.qty_required for bl in bom),
                start=Decimal(0),
            )

    costs: dict[int, Decimal | None] = {}
    for line in lines:
        if line.material_id is not None:
            costs[line.id] = Decimal(materials[line.material_id].avg_unit_cost)
        elif line.variant_id is not None:
            blended = variants[line.variant_id].avg_unit_cost
            costs[line.id] = Decimal(blended) if blended is not None else variant_costs.get(line.variant_id)
        else:
            blended = products[line.product_id].avg_unit_cost
            costs[line.id] = Decimal(blended) if blended is not None else base_costs.get(line.product_id)
    return costs


@dataclass(frozen=True)
class GroupedLine:
    """A stock take line with the headings it sits under, and the key it sorts by."""

    line: StockTakeLine
    section: str
    group: str
    subgroup: str
    name: str
    unit: str
    sort_key: tuple


def group_lines(
    lines: list[StockTakeLine],
    materials: dict,
    products: dict,
    variants: dict,
    location_order: dict[int, list[tuple]] | None = None,
) -> list[GroupedLine]:
    """Arrange a take's lines the way the stock itself is arranged.

        Products                 Materials
          Product category         Material category   (in its configured order)
            Parent SKU               Material type
              Variant

    Counting is walking, and someone walking a shelf counts related things together. A flat
    alphabetical list interleaves every category of material and separates a product from
    its own variants, which turns a count sheet into a hunt.

    Sorted here rather than left to the row ids the lines were created with. Ids would be
    cheaper — they already run in creation order — but they freeze the arrangement at the
    moment the take started, so recategorising a product afterwards would leave it filed
    under its old heading for the rest of the take's life.

    Reuses the lookups line_display_name already needs, so this costs no extra queries;
    Material.category_ref is selectin-loaded, so reading the sort order costs none either.
    """
    out: list[GroupedLine] = []
    for line in lines:
        name, unit = line_display_name(line, materials, products, variants)
        if line.location_id is not None or line.location_label:
            # A by-location sheet is arranged by place, so someone walking the shelves meets
            # them in order: the walk order from the Locations page, then the item. A place
            # since deleted has only its label, so sorts by that after the rest.
            label = line.location_label or ""
            out.append(
                GroupedLine(
                    line=line,
                    section="Location",
                    group=label,
                    subgroup="",
                    name=name,
                    unit=unit,
                    sort_key=(
                        -1,
                        (location_order or {}).get(line.location_id)
                        or [
                            (True, 0, locs._natural_key(part.strip()))
                            for part in label.split(locs.PATH_SEPARATOR.strip())
                            if part.strip()
                        ],
                        name.lower(),
                        line.id,
                    ),
                )
            )
            continue
        if line.material_id is not None:
            material = materials.get(line.material_id)
            group = (material.category_name if material else None) or ""
            subgroup = (material.material_type_name if material else None) or ""
            # Materials sort after products, hence the leading 1.
            sort_key = (
                1,
                _material_category_sort(material),
                (subgroup or _LAST).lower(),
                name.lower(),
                line.id,
            )
            out.append(
                GroupedLine(
                    line=line,
                    section="Materials",
                    group=group,
                    subgroup=subgroup,
                    name=name,
                    unit=unit,
                    sort_key=sort_key,
                )
            )
            continue

        product = products.get(line.product_id)
        group = (product.product_category_name if product else None) or ""
        # The parent SKU is what groups a product's variants together, and it is what a
        # sheet is read against. Products without one fall back to the name so they still
        # group with their own variants rather than all collecting under one blank heading.
        subgroup = (product.sku if product else None) or (product.name if product else "")
        variant = variants.get(line.variant_id) if line.variant_id is not None else None
        sort_key = (
            0,
            ((0, (group or _LAST).lower()) if group else (1, _LAST)),
            (subgroup or _LAST).lower(),
            (variant.variant_name.lower() if variant else ""),
            line.id,
        )
        out.append(
            GroupedLine(
                line=line,
                section="Products",
                group=group,
                subgroup=subgroup,
                name=name,
                unit=unit,
                sort_key=sort_key,
            )
        )

    out.sort(key=lambda g: g.sort_key)
    return out


__all__ = [
    "ApproveCounts",
    "GroupedLine",
    "approve_stock_take",
    "create_stock_take",
    "delete_stock_take",
    "get_take_or_404",
    "group_lines",
    "line_display_name",
    "preview_scope",
    "resolve_line",
    "resolve_unmoved",
    "set_line_count",
    "set_line_counts",
    "unresolved_variances",
]
