import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ordersApi } from "../../api/orders";
import type { OrderLine } from "../../api/types";
import { ErrorBanner } from "../common/ErrorBanner";
import { Modal } from "../common/Modal";
import { invalidateAfterLineChange } from "./lineQueries";

/** Takes finished blank units from stock and makes them this order line's personalised ones. */
export function PersonaliseDialog({ line, onClose }: { line: OrderLine; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { data: preview, error: previewError } = useQuery({
    queryKey: ["order-line-build-preview", line.id],
    queryFn: () => ordersApi.buildPreview(line.id),
    gcTime: 0,
  });
  const limit = preview ? Math.min(preview.free_stock, preview.shortfall) : 0;
  const [typed, setTyped] = useState<string | null>(null);
  const qty = typed ?? String(limit || "");
  const n = Number(qty);
  const mutation = useMutation({
    mutationFn: () => ordersApi.personalise(line.id, n),
    onSuccess: () => {
      invalidateAfterLineChange(queryClient);
      onClose();
    },
  });

  return (
    <Modal
      title="Personalise from stock"
      onClose={onClose}
      footer={
        <>
          <button onClick={onClose} className="rounded border border-slate-300 px-3 py-1.5 text-sm">
            Cancel
          </button>
          <button
            onClick={() => mutation.mutate()}
            disabled={!Number.isInteger(n) || n <= 0 || n > limit || mutation.isPending}
            className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white disabled:opacity-50"
          >
            Assign to this order
          </button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p>
          Takes finished blank stock and reserves it for this order, for something you add afterwards
          such as a printed name. It no longer counts as sellable.
        </p>
        {preview && (
          <p className="text-slate-600">
            This order needs {preview.shortfall} more; {preview.free_stock} blank in stock.
          </p>
        )}
        <label className="flex flex-col gap-1">
          Qty to personalise
          <input
            type="number"
            min={1}
            max={limit}
            step={1}
            value={qty}
            onChange={(e) => setTyped(e.target.value)}
            className="rounded border border-slate-300 px-2 py-1"
          />
        </label>
        <ErrorBanner error={previewError ?? mutation.error} />
      </div>
    </Modal>
  );
}
