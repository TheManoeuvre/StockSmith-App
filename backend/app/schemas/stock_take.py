import enum
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.stock_take import StockTakeLineStatus, StockTakeStatus


class StockTakeProgress(str, enum.Enum):
    """The take's headline state, derived from its lines rather than stored.

    `status` on the model is only ever open or closed. This splits a closed take by how
    much of it actually landed: `completed` when every line was counted and applied,
    `partially_completed` when some lines applied but others were left blank or flagged,
    and `closed` when it was closed without a single line being applied. An open take is
    always `open`.
    """

    open = "open"
    completed = "completed"
    partially_completed = "partially_completed"
    closed = "closed"


class ScopeItemRef(BaseModel):
    """One countable row: a material, or a product with or without a variant."""

    material_id: int | None = None
    product_id: int | None = None
    variant_id: int | None = None


class StockTakeScope(BaseModel):
    """What to count. Shared by preview-scope and create, so the preview is guaranteed to
    describe the same candidate set the take would actually contain."""

    include_materials: bool = False
    include_products: bool = False
    material_category_ids: list[int] = []
    product_category_ids: list[int] = []
    # Narrows to items whose cadence says they're due (services/abc.py). Combines with the
    # category/type filters rather than replacing them.
    overdue_only: bool = False
    # A hand-picked subset of whatever the filters above match. None means "everything the
    # filters match"; a list (even an empty one) means only those rows.
    selected_items: list[ScopeItemRef] | None = None
    # Count by place: what is kept in this location and everything inside it, one line per item
    # per place. Combines with the item filters above.
    location_id: int | None = None


class ScopeItemRead(ScopeItemRef):
    """A row the filters match, for the "Select items" picker."""

    name: str
    section: str  # "Materials" or "Products"
    group: str  # material category / product category, "" when ungrouped
    # When it was last counted, or None if it never has been.
    last_stock_take_at: datetime | None
    is_due: bool


class ScopeWarning(BaseModel):
    """A soft lock — the item is already being counted on another open take.

    Warned about, never blocked: two takes covering one item is unusual but not wrong, and
    refusing would leave someone stuck behind a take they'd forgotten to close.
    """

    name: str
    other_stock_take_id: int
    other_started_at: datetime


class ScopePreview(BaseModel):
    candidate_count: int
    material_count: int
    product_count: int
    scope_description: str
    warnings: list[ScopeWarning]


class StockTakeLineRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    material_id: int | None
    product_id: int | None
    variant_id: int | None
    name: str
    unit: str
    # Where this line sits in the sheet: Products or Materials, then the category, then the
    # parent SKU or material type. Resolved server-side so the count sheet, the CSV and the
    # variances list cannot drift into three different arrangements.
    section: str
    group: str
    subgroup: str
    # By-location takes: the place this line is about, as a path ("Workshop › Shelf"), and whether
    # it was added by hand because it turned up where it was not expected.
    location_id: int | None = None
    location_label: str | None = None
    # By-location lines: what applying did to the item's total (null until applied), and, while it
    # is still to apply, how much of the item is unplaced and so can absorb extra stock found.
    stock_change: Decimal | None = None
    unassigned_qty: Decimal | None = None
    found: bool = False
    expected_qty: Decimal
    # Finished-goods lines only: how much of expected_qty is picked for open orders and so
    # probably boxed rather than on the shelf.
    allocated_qty_at_start: Decimal | None
    counted_qty: Decimal | None
    # The date this item was last counted, present only when nothing has moved it since —
    # no adjustment, no delivery, no build, no order. The sheet marks these lines as low
    # risk: they are expected to confirm the figure rather than change it. None means
    # either that something has moved, or that the item has never been counted at all.
    unmoved_since: datetime | None
    notes: str | None
    status: StockTakeLineStatus
    system_qty_at_approval: Decimal | None
    conflict_reason: str | None
    # counted_qty - expected_qty, or None when nothing was counted. Computed rather than
    # stored so it can't drift from the two numbers it's derived from.
    delta: Decimal | None
    # What one unit costs today: a material's average unit cost, or a product/variant's build
    # cost from its BOM. None when the item has no BOM, meaning cost isn't tracked — which is
    # not the same as free. The sheet multiplies it by the delta to show the money at stake.
    unit_cost: Decimal | None = None


class StockTakeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: StockTakeStatus
    includes_materials: bool
    includes_products: bool
    overdue_only: bool
    location_id: int | None = None
    scope_description: str
    started_at: datetime
    closed_at: datetime | None
    notes: str | None
    # Days since started_at. Visibility only — a take is never auto-expired or auto-closed;
    # the longer one stays open the more lines land in manual review, and seeing that is
    # the point.
    open_days: int
    # Headline state for the list: open / completed / partially_completed / closed. Derived
    # from the lines — the stored `status` above is only ever open or closed.
    progress_status: StockTakeProgress
    line_count: int
    counted_count: int
    # Lines counted as something other than expected.
    difference_count: int
    # Rows that got a count on the sheet and were carried through — counted, applied, or
    # flagged. Unlike counted_count this survives approval, so a closed take's progress
    # still reads "37 / 40" rather than snapping back to zero once the counted lines move
    # on to their outcome.
    completed_count: int
    pending_count: int
    conflict_count: int


class StockTakeDetail(StockTakeRead):
    lines: list[StockTakeLineRead]


class StockTakeCreated(BaseModel):
    stock_take: StockTakeDetail
    warnings: list[ScopeWarning]


class LineCountUpdate(BaseModel):
    """None clears the count, which is not the same as zero — see StockTakeLine."""

    counted_qty: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class BulkLineCount(LineCountUpdate):
    line_id: int


class BulkLineCountRequest(BaseModel):
    lines: list[BulkLineCount]


class LineResolution(BaseModel):
    action: str  # accept_counted | accept_system | reset


class ApproveResult(BaseModel):
    stock_take: StockTakeDetail
    applied_count: int
    conflict_count: int
    skipped_count: int


class UnresolvedVariance(BaseModel):
    """A flagged line on a take that has since closed — a standing variance.

    Carries its take's id and date because the whole point of this view is to be readable
    without remembering which take a line came from.
    """

    line: StockTakeLineRead
    stock_take_id: int
    stock_take_closed_at: datetime | None


class StockTakeImportRow(BaseModel):
    row: int
    error: str


class StockTakeImportResult(BaseModel):
    matched: int
    skipped_blank: int
    failed: list[StockTakeImportRow]
    # False for a dry run, and false when on_error="fail" refused the whole file. The
    # client uses this to decide whether it still needs to confirm.
    applied: bool


class FoundLine(ScopeItemRef):
    """An item found in a place a by-location take did not expect it."""

    location_id: int
    counted_qty: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None
