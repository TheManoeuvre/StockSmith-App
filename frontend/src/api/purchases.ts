import { api, downloadCsv } from "./client";
import type { PriceReference, Purchase, PurchaseStatus } from "./types";

export interface PurchaseLineInput {
  /**
   * Present for a line that already exists, absent for a new one. The backend upserts on
   * this: send a line without its id and a purchase that has been received against will
   * refuse the whole save rather than duplicate the line and orphan its deliveries.
   */
  id?: number | null;
  material_id: number;
  qty: string;
  total_cost: string;
  notes?: string | null;
}

export interface PurchaseCreateInput {
  supplier_id?: number | null;
  supplier_order_number?: string | null;
  order_date?: string | null;
  expected_arrival_date?: string | null;
  notes?: string | null;
  delivery_cost?: string | null;
  lines: PurchaseLineInput[];
}

export interface PurchaseUpdateInput {
  supplier_id?: number | null;
  supplier_order_number?: string | null;
  order_date?: string | null;
  expected_arrival_date?: string | null;
  notes?: string | null;
  delivery_cost?: string | null;
}

export interface ReceiptLineInput {
  line_id: number;
  qty: string;
  /** Omit to let this delivery take its pro-rata share of the line total. */
  total_cost?: string | null;
}

export interface TrackingNumberInput {
  tracking_number: string;
  carrier?: string | null;
}

/** A suggested carrier for a tracking number: "history" repeats an earlier choice for this
 * supplier, "format" is only an estimate from the number's shape. Both null when nothing fits. */
export interface CarrierHint {
  carrier: string | null;
  source: "history" | "format" | null;
}

export interface ReceiptsInput {
  received_at?: string | null;
  notes?: string | null;
  /** The parcel this delivery arrived as. Omit for an untracked delivery. */
  tracking_number_id?: number | null;
  lines: ReceiptLineInput[];
  /** Lines whose remainder is never coming, closed along with this delivery. */
  close_line_ids?: number[];
}

export const purchasesApi = {
  list: (status?: PurchaseStatus) => api.get<Purchase[]>(`/purchases${status ? `?status_filter=${status}` : ""}`),
  get: (id: number) => api.get<Purchase>(`/purchases/${id}`),
  create: (input: PurchaseCreateInput) => api.post<Purchase>("/purchases", input),
  update: (id: number, input: PurchaseUpdateInput) => api.patch<Purchase>(`/purchases/${id}`, input),
  replaceLines: (id: number, lines: PurchaseLineInput[]) => api.put<Purchase>(`/purchases/${id}/lines`, lines),
  remove: (id: number) => api.delete<void>(`/purchases/${id}`),

  carrierHint: (trackingNumber: string, supplierId: number | null) =>
    api.get<CarrierHint>(
      `/purchases/carrier-hint?tracking_number=${encodeURIComponent(trackingNumber)}${
        supplierId != null ? `&supplier_id=${supplierId}` : ""
      }`,
    ),
  addTrackingNumber: (id: number, input: TrackingNumberInput) =>
    api.post<Purchase>(`/purchases/${id}/tracking-numbers`, input),
  updateTrackingNumber: (id: number, trackingId: number, input: Partial<TrackingNumberInput>) =>
    api.patch<Purchase>(`/purchases/${id}/tracking-numbers/${trackingId}`, input),
  /** Refused by the backend while a delivery is recorded against the number. */
  removeTrackingNumber: (id: number, trackingId: number) =>
    api.delete<Purchase>(`/purchases/${id}/tracking-numbers/${trackingId}`),

  /** Record one delivery, covering however many lines of the order arrived in it. */
  createReceipts: (id: number, input: ReceiptsInput) => api.post<Purchase>(`/purchases/${id}/receipts`, input),
  /** Undo one delivery. */
  deleteReceiptBatch: (id: number, batchId: string) =>
    api.delete<Purchase>(`/purchases/${id}/receipts?batch_id=${encodeURIComponent(batchId)}`),
  deleteReceipt: (id: number, receiptId: number) => api.delete<Purchase>(`/purchases/${id}/receipts/${receiptId}`),

  /** The rest of this line is never coming. */
  closeLine: (id: number, lineId: number, apportionRemainder: boolean) =>
    api.post<Purchase>(`/purchases/${id}/lines/${lineId}/close`, { apportion_remainder: apportionRemainder }),
  reopenLine: (id: number, lineId: number) => api.post<Purchase>(`/purchases/${id}/lines/${lineId}/reopen`),

  /** Shorthand for "all of it turned up, now" — one click from the list page. */
  receive: (id: number) => api.post<Purchase>(`/purchases/${id}/receive`),
  unreceive: (id: number) => api.post<Purchase>(`/purchases/${id}/unreceive`),
  exportCsv: () => downloadCsv("/purchases/export", "purchases.csv"),

  /** What each material last cost — feeds the new-purchase panel's per-line comparison.
   *  Prefers the most recent line from `supplierId`, falling back to any supplier. */
  priceReference: (supplierId: number | null, materialIds: number[]) =>
    api.post<PriceReference[]>("/purchases/price-reference", {
      supplier_id: supplierId,
      material_ids: materialIds,
    }),
};
