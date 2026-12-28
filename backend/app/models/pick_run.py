"""Pick lists (docs/plan-pick-pack.md §4). A run stores its lines when made: ticking moves stock,
so working them out again would change the list under the picker's feet."""

import enum
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, portable_enum


class PickLineState(str, enum.Enum):
    to_pick = "to_pick"
    picked = "picked"  # moved into Awaiting Orders
    not_found = "not_found"
    already = "already"  # was there when the list was made; nothing to do


class PickRun(Base):
    __tablename__ = "pick_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PickRunOrder(Base):
    __tablename__ = "pick_run_orders"
    __table_args__ = (UniqueConstraint("run_id", "order_id", name="uq_pick_run_orders_run_order"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("pick_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)


class PickRunLine(Base):
    __tablename__ = "pick_run_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("pick_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id", ondelete="CASCADE"), nullable=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=True)
    variant_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), nullable=True
    )
    # Where to take it from; NULL means no location is recorded.
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"), nullable=True)
    qty: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    state: Mapped[PickLineState] = mapped_column(
        portable_enum(PickLineState, name="pick_line_state"), nullable=False, default=PickLineState.to_pick
    )
    # [[order_id, "qty"], ...]: who this line's units are for.
    orders: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # The buyer's text, on a personalised line.
    note: Mapped[str | None] = mapped_column(String, nullable=True)
    # Set on the line made for the remainder of a short pick, so undoing the pick can merge it back.
    split_from_id: Mapped[int | None] = mapped_column(
        ForeignKey("pick_run_lines.id", ondelete="CASCADE"), nullable=True
    )
