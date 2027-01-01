import type { Order } from "../api/types";
import { canPack, isPacked } from "./packing";

/**
 * The date that actually matters for "when must this be dealt with by" — decided
 * (2026-09-29) to merge into one column/sort across every platform rather than showing
 * ship_by_date and collect_by separately: collect_by for a Square collect order,
 * ship_by_date for everything else (a Square delivery order's ship_by_date is never
 * populated — Square reports no date field at all for a shipment fulfilment — so it falls
 * back to null there the same as any other order the marketplace didn't report one for).
 */
export function effectiveDueDate(order: Order): string | null {
  return order.fulfilment_method === "collect" ? order.collect_by : order.ship_by_date;
}

export interface OrderFulfilment {
  /** Short state name for the list column / the slide-over's Fulfilment stat tile. */
  label: string;
  /** Tailwind text-colour class for the label and its status dot. */
  toneClass: string;
  /** The one-line explanation under the label. */
  detail: string;
  /** The inline action the row offers, if any. "open" just opens the slide-over. */
  action?: { label: string; kind: "allocate" | "ship" | "pack" | "open" };
  /** Set only when shipped and the marketplace reported a tracking number — lets the
   * Fulfilment column render a copy-to-clipboard button next to it. */
  trackingNumber?: string;
}

/**
 * Derives an order's fulfilment state from what's already on the `Order` + its `lines` — no
 * extra fetch. Mirrors the reviewed design's Fulfilment column (state dot · label · detail ·
 * action button), mapped onto the fields the API actually returns (allocated/shipped/mapping
 * per line, not the design's buildable/packaging-short signals which aren't on the payload).
 */
export function orderFulfilment(order: Order): OrderFulfilment {
  // A marketplace reported this order cancelled (or its payment reversed), but nothing
  // local has changed yet — the reserved stock is still held until a human confirms a
  // scrap/return-to-stock decision. Checked first: this can be true alongside any status
  // (not allocated, part allocated, ready to ship) and is the most actionable state on the
  // row — a cancelled-looking order that's silently still holding stock is exactly what a
  // low-stock alert can fire on with nothing here to explain why.
  if (order.pending_marketplace_cancellation) {
    return {
      label: "Cancellation pending review",
      toneClass: "text-red-700",
      detail: "Marketplace reports this order cancelled: stock stays reserved until confirmed",
      action: { label: "Review", kind: "open" },
    };
  }
  // Shipped, but a sync found a second label and nobody has said what went in that
  // parcel yet — the backend lists this under "awaiting" for the same reason.
  if (order.replacement_parcels_need_review) {
    return {
      label: "Replacement to complete",
      toneClass: "text-amber-700",
      detail: "A second shipping label was detected: record what was sent",
      action: { label: "Complete", kind: "open" },
      trackingNumber: order.tracking_number ?? undefined,
    };
  }
  if (order.status === "shipped") {
    return {
      label: "Shipped",
      toneClass: "text-slate-500",
      detail: order.tracking_number
        ? `${order.carrier ? `${order.carrier} · ` : ""}${order.tracking_number}`
        : (order.shipping_profile_name ?? "no shipping profile"),
      trackingNumber: order.tracking_number ?? undefined,
    };
  }
  if (order.status === "cancelled") {
    return { label: "Cancelled", toneClass: "text-slate-400", detail: "" };
  }

  const unmapped = order.lines.filter((l) => l.needs_mapping).length;
  if (unmapped > 0) {
    return {
      label: "Needs mapping",
      toneClass: "text-amber-700",
      detail: `Map ${unmapped} SKU${unmapped === 1 ? "" : "s"} to fulfil`,
      action: { label: "Fix", kind: "open" },
    };
  }

  const ordered = order.lines.reduce((sum, l) => sum + l.ordered_qty, 0);
  const allocated = order.lines.reduce((sum, l) => sum + l.allocated_qty, 0);

  if (order.lines.length > 0 && order.lines.every((l) => l.allocated_qty >= l.ordered_qty)) {
    const detail = order.box_label ?? "All units allocated";
    if (isPacked(order)) {
      return { label: "Packed", toneClass: "text-violet-700", detail, action: { label: "Ship", kind: "ship" } };
    }
    return {
      label: "Awaiting packing",
      toneClass: "text-emerald-700",
      detail,
      // An order that can't be packed yet (box check) still offers Ship, which explains why not.
      action: canPack(order) ? { label: "Pack", kind: "pack" } : { label: "Ship", kind: "ship" },
    };
  }
  if (allocated > 0) {
    return {
      label: "Part allocated",
      toneClass: "text-blue-700",
      detail: `${allocated} of ${ordered} units`,
      action: { label: "Allocate", kind: "allocate" },
    };
  }
  return {
    label: "Not allocated",
    toneClass: "text-slate-500",
    detail: "Nothing reserved yet",
    action: { label: "Allocate", kind: "allocate" },
  };
}
