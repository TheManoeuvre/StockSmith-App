import { api } from "./client";
import type { ListingPlatform } from "./types";

export interface PackLine {
  id: number;
  name: string | null;
  sku: string | null;
  qty: number;
  personalisation: string | null;
}

export interface PackOrder {
  order_id: number;
  ref: string;
  platform: ListingPlatform | null;
  due: string | null;
  shipping_profile_name: string | null;
  packed: boolean;
  box: string | null;
  lines: PackLine[];
}

export const packingApi = {
  /** Null means every order that is ready to pack. */
  list: (orderIds: number[] | null) => {
    const query = new URLSearchParams((orderIds ?? []).map((id) => ["order_id", String(id)])).toString();
    return api.get<{ orders: PackOrder[]; problems: string[] }>(`/orders/pack-list${query ? `?${query}` : ""}`);
  },
  setPacked: (orderIds: number[], packed: boolean) =>
    api.post<{ order_ids: number[]; problems: string[] }>("/orders/pack", { order_ids: orderIds, packed }),
};
