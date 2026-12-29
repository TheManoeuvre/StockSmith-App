from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.purchase import PurchaseStatus


class PurchaseLineInput(BaseModel):
    # Present for a line that already exists, absent for one being added. PUT /lines is an
    # upsert keyed on this, not the delete-and-reinsert it used to be — line identity has to
    # survive an edit now that receipts hang off it.
    id: int | None = None
    material_id: int
    qty: Decimal = Field(ge=0)
    total_cost: Decimal
    notes: str | None = None


class TrackingNumberInput(BaseModel):
    tracking_number: str
    carrier: str | None = None


class CarrierHintRead(BaseModel):
    """A suggested carrier for a tracking number. `source` is "history" when it repeats what was
    chosen for this supplier before, "format" when it is only an estimate from the number."""

    carrier: str | None = None
    source: str | None = None


class TrackingNumberUpdate(BaseModel):
    tracking_number: str | None = None
    carrier: str | None = None


class TrackingNumberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    purchase_id: int
    tracking_number: str
    carrier: str | None = None
    # NULL while the parcel is still awaited; otherwise when its latest delivery arrived.
    delivered_at: datetime | None = None


class PurchaseCreate(BaseModel):
    supplier_id: int | None = None
    supplier_order_number: str | None = None
    order_date: date | None = None
    expected_arrival_date: date | None = None
    notes: str | None = None
    delivery_cost: Decimal | None = None
    tracking_numbers: list[TrackingNumberInput] = []
    lines: list[PurchaseLineInput]


class PurchaseUpdate(BaseModel):
    supplier_id: int | None = None
    supplier_order_number: str | None = None
    order_date: date | None = None
    expected_arrival_date: date | None = None
    notes: str | None = None
    delivery_cost: Decimal | None = None


class PriceReferenceRequest(BaseModel):
    """"What did we last pay for these materials?" — asked once per open new-purchase panel,
    re-asked when the supplier or the set of materials on the draft changes."""

    supplier_id: int | None = None
    material_ids: list[int]


class PriceReferenceEntry(BaseModel):
    material_id: int
    # total_cost / qty of the chosen line — the frontend does the 4dp/2dp display rounding.
    unit_cost: Decimal
    qty: Decimal
    total_cost: Decimal
    supplier_id: int | None
    supplier_name: str | None
    purchase_id: int
    purchase_ref: str | None
    at: date
    # The chosen line's supplier matches the one asked about (vs a fallback to any supplier).
    same_supplier: bool


class PurchaseReceiptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    purchase_line_id: int
    qty: Decimal
    # NULL means this delivery took its pro-rata share of the line total rather than being
    # billed separately — see services/costing.py for how the share is worked out.
    total_cost: Decimal | None
    received_at: datetime
    notes: str | None = None
    batch_id: str | None = None
    tracking_number_id: int | None = None


class PurchaseReceiptLineInput(BaseModel):
    line_id: int
    qty: Decimal
    total_cost: Decimal | None = None


class PurchaseReceiptsCreate(BaseModel):
    """One delivery, covering however many lines of the order turned up in it."""

    received_at: datetime | None = None
    notes: str | None = None
    # The parcel this delivery arrived as, if tracked. Must belong to this order.
    tracking_number_id: int | None = None
    lines: list[PurchaseReceiptLineInput]
    # Lines whose remainder is never coming, closed in the same transaction as the delivery
    # so a dropped connection can't record one without the other. No cost is apportioned.
    close_line_ids: list[int] = []


class PurchaseLineCloseInput(BaseModel):
    # True when the supplier billed for the whole line but shipped short, so the goods that
    # did arrive should carry the full charge.
    apportion_remainder: bool = False


class PurchaseLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    purchase_id: int
    material_id: int
    qty: Decimal
    total_cost: Decimal
    notes: str | None = None
    closed_at: datetime | None = None
    received_qty: Decimal = Decimal(0)
    outstanding_qty: Decimal = Decimal(0)
    receipts: list[PurchaseReceiptRead] = []


class MaterialStockHistoryRead(BaseModel):
    """A single row in a material's unified stock timeline, merged and ordered
    chronologically. Used by GET /materials/{id}/stock-history.

    Five kinds. 'purchase' is a delivery that happened, dated when it arrived, and those
    plus 'adjustment'/'build'/'scrap' rows account for current_qty exactly.
    'purchase_outstanding' is what is still on order — shown on the same timeline because
    that is where someone looks for it, but deliberately a different kind, because it has
    not moved any stock. 'build' and 'scrap' are adjustments written by services/builds.py
    (successful build consumption / failed-build scrap), split out of the generic
    'adjustment' bucket so the timeline says what actually happened."""

    id: int
    kind: Literal["purchase", "purchase_outstanding", "adjustment", "build", "scrap"]
    at: datetime
    qty: Decimal
    total_cost: Decimal | None
    status: PurchaseStatus | None
    supplier_name: str | None
    reason: str | None
    mode: str | None
    target_qty: Decimal | None
    product_id: int | None
    product_name: str | None
    variant_id: int | None
    order_id: int | None
    # Set for 'purchase'/'purchase_outstanding' rows only — links the row to its PO.
    purchase_id: int | None


class PurchaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: int | None
    supplier_name: str | None = None
    # Non-null when the supplier has a logo; the cache key for GET /suppliers/{id}/logo.
    supplier_logo_updated_at: datetime | None = None
    supplier_order_number: str | None = None
    order_date: date
    expected_arrival_date: date | None = None
    status: PurchaseStatus
    received_at: datetime | None
    notes: str | None
    delivery_cost: Decimal | None = None
    created_at: datetime
    updated_at: datetime
    tracking_numbers: list[TrackingNumberRead] = []
    lines: list[PurchaseLineRead] = []
