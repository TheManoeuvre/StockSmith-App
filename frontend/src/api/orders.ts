import { api, downloadCsv } from "./client";
import type {
  BoxCheck,
  BoxCheckConfirmInput,
  BoxCheckPreview,
  ListingPlatform,
  ManualOrderChannel,
  Order,
  OrderKittingOverrideLine,
  OrderKittingSummary,
  OrderPage,
  OrderStatus,
  ReplacementParcelReason,
} from "./types";

/** What "Build and allocate" suggests for one order line. */
export interface LineBuildPreview {
  shortfall: number;
  free_stock: number;
  /** Units to build: the shortfall less what is already free on the shelf. */
  suggested_qty: number;
  can_build: boolean;
  /** Why it can't be built (no recipe, a bundle, a disabled variation). */
  reason: string | null;
  /** The line needs a unit of its own, so blank stock doesn't reduce what to build. */
  custom: boolean;
}

/** An open order line waiting for a personalised unit. */
export interface BuildTarget {
  line_id: number;
  order_id: number;
  platform: ListingPlatform | null;
  manual_channel: ManualOrderChannel | null;
  external_order_id: string | null;
  variation_text: string | null;
  shortfall: number;
}

export type ReturnDisposition = "scrap" | "return_to_stock";

export interface CancellationKittingMaterial {
  material_id: number;
  material_name: string;
  // Order-level total actually consumed, from the kitting ledger — not a per-unit rate.
  qty: string;
}

export interface CancellationLineOption {
  order_line_id: number;
  product_id: number | null;
  variant_id: number | null;
  product_name: string | null;
  variant_name: string | null;
  pending_qty: number;
  shipped_qty: number;
  personalised: boolean;
  default_product_disposition: ReturnDisposition;
  kitting_materials: CancellationKittingMaterial[];
  default_kitting_disposition: ReturnDisposition;
}

export interface CancellationPreview {
  order_id: number;
  already_cancelled: boolean;
  lines: CancellationLineOption[];
}

export interface LineCancellationDecision {
  order_line_id: number;
  product_disposition: ReturnDisposition;
  kitting_disposition?: ReturnDisposition;
}

export interface OrderCancelRequest {
  line_decisions: LineCancellationDecision[];
  reason?: string | null;
}

export interface OrderLineInput {
  product_id?: number | null;
  variant_id?: number | null;
  ordered_qty: number;
  unit_price?: string | null;
  currency?: string | null;
}

export interface OrderCreateInput {
  buyer_name?: string | null;
  buyer_note?: string | null;
  notes?: string | null;
  currency?: string | null;
  shipping_profile_id?: number | null;
  shipping_charged?: string | null;
  manual_channel?: ManualOrderChannel | null;
  lines: OrderLineInput[];
}

export interface OrderUpdateInput {
  buyer_name?: string | null;
  buyer_note?: string | null;
  notes?: string | null;
  shipping_profile_id?: number | null;
  shipping_charged?: string | null;
}

export interface ReplacementParcelItemInput {
  product_id?: number | null;
  variant_id?: number | null;
  material_id?: number | null;
  qty: string;
}

export interface ReplacementParcelCreateInput {
  reason: ReplacementParcelReason;
  postage_cost?: string | null;
  postage_charge_id?: number | null;
  /** A sync placeholder this parcel completes; the backend retires it. */
  completes_parcel_id?: number | null;
  tracking_number?: string | null;
  carrier?: string | null;
  notes?: string | null;
  sent_at?: string | null;
  items: ReplacementParcelItemInput[];
}

/** Metadata only — items are never edited in place (delete and re-record). Only the
 *  keys present are written, so `postage_charge_id: null` unlinks a label. */
export interface ReplacementParcelUpdateInput {
  reason?: ReplacementParcelReason;
  postage_cost?: string | null;
  postage_charge_id?: number | null;
  tracking_number?: string | null;
  carrier?: string | null;
  notes?: string | null;
  sent_at?: string | null;
  needs_review?: boolean;
}

// "box-check": several parcel boxes nobody has confirmed. "marketplace-shipped": the marketplace
// shipped it but it's still open here, with its stock reserved.
export type OrderListFilter = "box-check" | "marketplace-shipped";

export const ordersApi = {
  list: (
    limit: number,
    offset: number,
    status?: OrderStatus | "awaiting",
    q?: string,
    // A cross-tab filter: replaces the status tab rather than narrowing it.
    filter?: OrderListFilter,
  ) => {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (status) params.set("status_filter", status);
    if (q) params.set("q", q);
    if (filter === "box-check") params.set("needs_box_check", "true");
    if (filter === "marketplace-shipped") params.set("marketplace_shipped", "true");
    return api.get<OrderPage>(`/orders?${params.toString()}`);
  },
  get: (id: number) => api.get<Order>(`/orders/${id}`),
  create: (input: OrderCreateInput) => api.post<Order>("/orders", input),
  update: (id: number, input: OrderUpdateInput) => api.patch<Order>(`/orders/${id}`, input),
  remove: (id: number) => api.delete<void>(`/orders/${id}`),
  cancellationPreview: (id: number) => api.get<CancellationPreview>(`/orders/${id}/cancellation-preview`),
  cancel: (id: number, payload: OrderCancelRequest) => api.post<Order>(`/orders/${id}/cancel`, payload),
  ship: (id: number) => api.post<Order>(`/orders/${id}/ship`),
  allocate: (id: number) => api.post<Order>(`/orders/${id}/allocate`),
  updateLineQty: (lineId: number, orderedQty: number) =>
    api.patch<Order>(`/orders/lines/${lineId}`, { ordered_qty: orderedQty }),
  unassignLine: (lineId: number, qty: number, backToStock = false) =>
    api.post<Order>(`/orders/lines/${lineId}/unassign`, { qty, back_to_stock: backToStock }),
  setPersonalised: (lineId: number, personalised: boolean) =>
    api.patch<Order>(`/orders/lines/${lineId}/personalised`, { personalised }),
  personalise: (lineId: number, qty: number) => api.post<Order>(`/orders/lines/${lineId}/personalise`, { qty }),
  reassign: (lineId: number, targetLineId: number, qty: number) =>
    api.post<Order>(`/orders/lines/${lineId}/reassign`, { target_line_id: targetLineId, qty }),
  buildTargets: (productId: number, variantId: number | null) =>
    api.get<BuildTarget[]>(
      `/orders/build-targets/${productId}${variantId != null ? `?variant_id=${variantId}` : ""}`,
    ),
  buildPreview: (lineId: number) => api.get<LineBuildPreview>(`/orders/lines/${lineId}/build-preview`),
  buildAndAllocate: (lineId: number, input: { qty_built: number; qty_failed: number; notes?: string | null }) =>
    api.post<Order>(`/orders/lines/${lineId}/build-and-allocate`, input),
  correctShipped: (lineId: number, qty: number) =>
    api.post<Order>(`/orders/lines/${lineId}/correct-shipped`, { qty }),
  mapSku: (lineId: number, input: { product_id?: number | null; variant_id?: number | null }) =>
    api.post<Order>(`/orders/lines/${lineId}/map-sku`, input),
  // Give a variation (its product is implied), or a product that has no variations.
  substituteLine: (
    lineId: number,
    input: { variant_id?: number | null; product_id?: number | null; qty: number; reason?: string | null },
  ) =>
    api.post<Order>(`/orders/lines/${lineId}/substitute`, input),
  undoSubstitution: (substitutionId: number) =>
    api.post<Order>(`/orders/substitutions/${substitutionId}/undo`),
  createProductAndMap: (lineId: number, input: { name: string; sku?: string | null }) =>
    api.post<Order>(`/orders/lines/${lineId}/create-product-and-map`, input),
  createReplacementParcel: (id: number, input: ReplacementParcelCreateInput) =>
    api.post<Order>(`/orders/${id}/replacement-parcels`, input),
  updateReplacementParcel: (parcelId: number, input: ReplacementParcelUpdateInput) =>
    api.patch<Order>(`/orders/replacement-parcels/${parcelId}`, input),
  deleteReplacementParcel: (parcelId: number) => api.delete<Order>(`/orders/replacement-parcels/${parcelId}`),
  getKittingOverrides: (id: number) => api.get<OrderKittingSummary>(`/orders/${id}/kitting-overrides`),
  replaceKittingOverrides: (id: number, overrides: OrderKittingOverrideLine[]) =>
    api.put<OrderKittingSummary>(`/orders/${id}/kitting-overrides`, overrides),
  getBoxCheck: (id: number) => api.get<BoxCheck>(`/orders/${id}/box-check`),
  previewBoxCheck: (id: number, input: BoxCheckConfirmInput) =>
    api.post<BoxCheckPreview>(`/orders/${id}/box-check/preview`, input),
  confirmBoxCheck: (id: number, input: BoxCheckConfirmInput) => api.put<Order>(`/orders/${id}/box-check`, input),
  markBoxCheckReviewed: (id: number) => api.post<Order>(`/orders/${id}/box-check/reviewed`),
  exportCsv: () => downloadCsv("/orders/export", "orders.csv"),
};
