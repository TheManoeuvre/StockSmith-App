import { api } from "./client";

export type PickLineState = "to_pick" | "picked" | "not_found" | "already";

export interface PickLine {
  id: number;
  material_id: number | null;
  product_id: number | null;
  variant_id: number | null;
  name: string;
  sku: string | null;
  unit: string;
  location_id: number | null;
  location_path: string[] | null;
  qty: string;
  state: PickLineState;
  orders: { order_id: number; ref: string; qty: string }[];
  /** The buyer's text, on a personalised line. */
  note: string | null;
}

export interface PickRun {
  id: number;
  created_at: string;
  finished_at: string | null;
  order_ids: number[];
  order_refs: string[];
  /** Already in walk order. */
  lines: PickLine[];
  problems?: string[];
}

export interface PickRunSummary {
  id: number;
  created_at: string;
  order_count: number;
  picked: number;
  to_pick: number;
}

export interface PickReadiness {
  ready: number[];
  /** Order id to why it can't go on a list now. */
  excluded: Record<string, string>;
}

/** An order with this reason is left out of "Pick ready orders" but can still be chosen by hand. */
export const ALREADY_PICKED = "Already picked.";

export const pickRunsApi = {
  open: () => api.get<PickRunSummary[]>("/pick-runs"),
  readiness: () => api.get<PickReadiness>("/pick-runs/ready"),
  /** Null picks every ready order. */
  create: (order_ids: number[] | null) => api.post<PickRun>("/pick-runs", { order_ids }),
  get: (id: number) => api.get<PickRun>(`/pick-runs/${id}`),
  pick: (id: number, lineId: number, found: string | null) =>
    api.post<PickRun>(`/pick-runs/${id}/lines/${lineId}/pick`, { found }),
  unpick: (id: number, lineId: number) => api.post<PickRun>(`/pick-runs/${id}/lines/${lineId}/unpick`),
  pickAll: (id: number) => api.post<PickRun>(`/pick-runs/${id}/pick-all`),
  finish: (id: number) => api.post<PickRun>(`/pick-runs/${id}/finish`),
};
