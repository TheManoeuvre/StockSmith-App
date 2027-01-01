import type { Order } from "../api/types";

/** Packed only means something while the order is still waiting to go. */
export function isPacked(order: Order): boolean {
  return order.status === "allocated" && order.packed_at != null;
}

/** Mirrors the backend's gate (services/packing.py): fully allocated, box confirmed, not being cancelled. */
export function canPack(order: Order): boolean {
  return order.status === "allocated" && !order.needs_box_check && !order.pending_marketplace_cancellation;
}
