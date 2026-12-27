import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ordersApi } from "../../api/orders";
import type { OrderLine } from "../../api/types";
import { PutAwayModal } from "../locations/PutAwayModal";
import { ErrorBanner } from "../common/ErrorBanner";
import { Modal } from "../common/Modal";

/**
 * "Build and allocate" for one order row: records a build of the product and reserves the
 * result for this line only, in one step. For an order the marketplace shows shipped but that
 * had no stock when it synced. It does not ship the order: press Ship afterwards.
 *
 * The quantity is pre-filled with what the line is short of, less anything already free on
 * the shelf. Failed units use the default "which materials were burned" rule; the product's
 * Stock tab has the full per-material controls (see docs/help/builds-and-failures.md).
 */
export function BuildAndAllocateDialog({ line, onClose }: { line: OrderLine; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { data: preview, error: previewError } = useQuery({
    queryKey: ["order-line-build-preview", line.id],
    queryFn: () => ordersApi.buildPreview(line.id),
    // A preview is only true until stock changes; never reuse an old one.
    gcTime: 0,
  });
  const [qtyBuilt, setQtyBuilt] = useState<string | null>(null);
  const [qtyFailed, setQtyFailed] = useState("0");
  const [notes, setNotes] = useState("");

  const built = qtyBuilt ?? String(preview?.suggested_qty ?? "");
  const builtNum = Number(built);
  const failedNum = Number(qtyFailed);
  const valid =
    Number.isInteger(builtNum) && builtNum >= 0 && Number.isInteger(failedNum) && failedNum >= 0;
  const buildsAnything = builtNum > 0 || failedNum > 0;
  const blocked = preview != null && !preview.can_build && buildsAnything;

  const mutation = useMutation({
    mutationFn: () =>
      ordersApi.buildAndAllocate(line.id, {
        qty_built: builtNum,
        qty_failed: failedNum,
        notes: notes.trim() || null,
      }),
    onSuccess: () => {
      for (const key of ["orders", "order-counts", "products", "materials", "dashboard-summary", "notifications"]) {
        queryClient.invalidateQueries({ queryKey: [key] });
      }
      // Offer somewhere for the new units to go; this row's share is for the order.
      if (builtNum > 0 && line.product_id != null) setPutAway(true);
      else onClose();
    },
  });
  const [putAway, setPutAway] = useState(false);

  const name = `${line.product_name ?? "this product"}${line.variant_name ? ` (${line.variant_name})` : ""}`;

  if (putAway) {
    return (
      <PutAwayModal
        title="Where did these go?"
        items={[
          {
            ref: { product_id: line.product_id, variant_id: line.variant_id },
            name,
            qty: builtNum,
            forOrders: Math.min(builtNum, preview?.shortfall ?? builtNum),
          },
        ]}
        onClose={onClose}
      />
    );
  }

  return (
    <Modal
      title="Build and allocate"
      onClose={onClose}
      footer={
        <>
          <button onClick={onClose} className="rounded border border-slate-300 px-3 py-1.5 text-sm">
            Cancel
          </button>
          <button
            onClick={() => mutation.mutate()}
            disabled={!preview || !valid || blocked || mutation.isPending}
            className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white disabled:opacity-50"
          >
            {buildsAnything ? "Build and allocate" : "Allocate"}
          </button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p>
          <span className="font-medium">{name}</span>: {line.ordered_qty} ordered,{" "}
          {line.allocated_qty} allocated.
        </p>
        {preview && (
          <p className="text-slate-600">
            Short by {preview.shortfall}
            {preview.custom
              ? ". This order needs its own units, so blank stock isn't used. "
              : `, with ${preview.free_stock} free on the shelf. `}
            Building takes the recipe's materials out of stock and reserves the new units for this line only.
            It does not ship the order.
          </p>
        )}
        {preview && !preview.can_build && <p className="text-amber-700">{preview.reason}</p>}
        <label className="flex flex-col gap-1">
          Qty to build
          <input
            type="number"
            min={0}
            step={1}
            value={built}
            onChange={(e) => setQtyBuilt(e.target.value)}
            className="rounded border border-slate-300 px-2 py-1"
          />
        </label>
        <label className="flex flex-col gap-1">
          Qty failed
          <input
            type="number"
            min={0}
            step={1}
            value={qtyFailed}
            onChange={(e) => setQtyFailed(e.target.value)}
            className="rounded border border-slate-300 px-2 py-1"
          />
        </label>
        <label className="flex flex-col gap-1">
          Notes (optional)
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="rounded border border-slate-300 px-2 py-1"
          />
        </label>
        <ErrorBanner error={previewError ?? mutation.error} />
      </div>
    </Modal>
  );
}
