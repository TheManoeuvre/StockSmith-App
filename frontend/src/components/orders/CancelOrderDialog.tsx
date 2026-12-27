import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import {
  ordersApi,
  type LineCancellationDecision,
  type ReturnDisposition,
} from "../../api/orders";
import { PutAwayModal, type PutAwayItem } from "../locations/PutAwayModal";
import { ErrorBanner } from "../common/ErrorBanner";
import { Modal } from "../common/Modal";
import { displayQty } from "../../lib/format";

// Per-line scrap/return-to-stock prompt for cancelling or returning an order — see
// docs/plan-marketplace-integrations.md Section 4. Replaces the old one-click cancel,
// which silently returned everything to stock and flatly refused anything with shipped
// units.
export function CancelOrderDialog({
  orderId,
  onClose,
  onCancelled,
}: {
  orderId: number;
  onClose: () => void;
  onCancelled: () => void;
}) {
  const queryClient = useQueryClient();
  const { data: preview, isLoading } = useQuery({
    queryKey: ["orders", orderId, "cancellation-preview"],
    queryFn: () => ordersApi.cancellationPreview(orderId),
  });
  const [decisions, setDecisions] = useState<
    Record<number, LineCancellationDecision>
  >({});
  const [reason, setReason] = useState("");
  const [putAway, setPutAway] = useState<PutAwayItem[] | null>(null);

  useEffect(() => {
    if (!preview) return;
    const initial: Record<number, LineCancellationDecision> = {};
    for (const line of preview.lines) {
      initial[line.order_line_id] = {
        order_line_id: line.order_line_id,
        product_disposition: line.default_product_disposition,
        kitting_disposition:
          line.shipped_qty > 0 ? line.default_kitting_disposition : undefined,
      };
    }
    setDecisions(initial);
  }, [preview]);

  const setProductDisposition = (lineId: number, value: ReturnDisposition) =>
    setDecisions((d) => ({
      ...d,
      [lineId]: {
        ...d[lineId],
        order_line_id: lineId,
        product_disposition: value,
      },
    }));
  const setKittingDisposition = (lineId: number, value: ReturnDisposition) =>
    setDecisions((d) => ({
      ...d,
      [lineId]: {
        ...d[lineId],
        order_line_id: lineId,
        kitting_disposition: value,
      },
    }));

  const cancelMutation = useMutation({
    mutationFn: () =>
      ordersApi.cancel(orderId, {
        line_decisions: Object.values(decisions),
        reason: reason || null,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      queryClient.invalidateQueries({ queryKey: ["order-counts"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      // Only what was already shipped comes back in; unshipped units never left stock.
      const back: PutAwayItem[] = (preview?.lines ?? [])
        .filter(
          (l) =>
            l.shipped_qty > 0 &&
            l.product_id != null &&
            decisions[l.order_line_id]?.product_disposition === "return_to_stock",
        )
        .map((l) => ({
          ref: { product_id: l.product_id, variant_id: l.variant_id },
          name: `${l.product_name ?? "Product"}${l.variant_name ? ` — ${l.variant_name}` : ""}`,
          qty: l.shipped_qty,
        }));
      // Two lines of one product are one thing to put away.
      const merged = new Map<string, PutAwayItem>();
      for (const item of back) {
        const key = `${item.ref.product_id}-${item.ref.variant_id}`;
        merged.set(key, { ...item, qty: item.qty + (merged.get(key)?.qty ?? 0) });
      }
      if (merged.size > 0) setPutAway([...merged.values()]);
      else onCancelled();
    },
  });

  if (putAway) {
    return <PutAwayModal title="Where did the returns go?" items={putAway} onClose={onCancelled} />;
  }

  return (
    <Modal
      title="Cancel order"
      maxWidth="max-w-2xl"
      // Escape/backdrop must not dismiss mid-cancel — the mutation is already committing.
      onClose={cancelMutation.isPending ? () => {} : onClose}
      footer={
        <>
          <button
            onClick={onClose}
            className="rounded-md border border-slate-300 px-4 py-2 text-sm"
          >
            Back
          </button>
          <button
            onClick={() => cancelMutation.mutate()}
            disabled={cancelMutation.isPending || isLoading}
            className="rounded-md bg-red-600 px-4 py-2 text-sm text-white disabled:opacity-50"
          >
            {cancelMutation.isPending ? "Cancelling…" : "Confirm cancellation"}
          </button>
        </>
      }
    >
      {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {preview && preview.lines.length === 0 && (
        <p className="text-sm text-slate-600">
          Nothing allocated or shipped on this order: it'll just be marked
          cancelled.
        </p>
      )}
      <div className="flex flex-col gap-4">
        {preview?.lines.map((line) => (
          <div
            key={line.order_line_id}
            className="rounded border border-slate-200 p-3"
          >
            <p className="font-medium">
              {line.product_name ?? `Product #${line.product_id}`}
              {line.variant_name ? ` (${line.variant_name})` : ""}
            </p>

            {line.personalised && (
              <p className="mt-2 text-sm text-slate-600">
                Personalised: {line.pending_qty + line.shipped_qty} unit(s) will not go back on sale.
                {line.pending_qty > 0 && " To use one for another order, move it with Unassign first."}
              </p>
            )}

            {!line.personalised && line.pending_qty > 0 && (
              <div className="mt-2 text-sm">
                <p className="text-slate-500">
                  {line.pending_qty} unit(s) reserved, not yet shipped
                </p>
                <DispositionRadio
                  name={`product-pending-${line.order_line_id}`}
                  value={decisions[line.order_line_id]?.product_disposition}
                  onChange={(v) => setProductDisposition(line.order_line_id, v)}
                  returnLabel="Return to stock (releases the reservation, default)"
                  scrapLabel="Scrap (releases the reservation and writes off the stock)"
                />
              </div>
            )}

            {line.shipped_qty > 0 && (
              <div className="mt-2 text-sm">
                <p className="text-slate-500">
                  {line.shipped_qty} unit(s) already shipped
                </p>
                {!line.personalised && (
                  <DispositionRadio
                    name={`product-shipped-${line.order_line_id}`}
                    value={decisions[line.order_line_id]?.product_disposition}
                    onChange={(v) => setProductDisposition(line.order_line_id, v)}
                    returnLabel="Return to stock (resellable, default)"
                    scrapLabel="Scrap (damaged or unsellable, no stock credit)"
                  />
                )}
                {line.kitting_materials.length > 0 && (
                  <div className="mt-2 rounded bg-slate-50 p-2">
                    <p className="text-xs text-slate-500">
                      Kitting:{" "}
                      {line.kitting_materials
                        .map((m) => `${m.material_name} ×${displayQty(m.qty)}`)
                        .join(", ")}
                    </p>
                    <DispositionRadio
                      name={`kitting-${line.order_line_id}`}
                      value={decisions[line.order_line_id]?.kitting_disposition}
                      onChange={(v) =>
                        setKittingDisposition(line.order_line_id, v)
                      }
                      returnLabel="Return to stock (came back reusable)"
                      scrapLabel="Scrap (already consumed, can't be un-used, default)"
                    />
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      <label className="mt-4 flex flex-col gap-1 text-sm">
        <span className="text-slate-500">Reason (optional)</span>
        <input
          className="rounded-md border border-slate-300 px-2 py-1.5"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <ErrorBanner error={cancelMutation.error} />
    </Modal>
  );
}

function DispositionRadio({
  name,
  value,
  onChange,
  returnLabel,
  scrapLabel,
}: {
  name: string;
  value: ReturnDisposition | undefined;
  onChange: (value: ReturnDisposition) => void;
  returnLabel: string;
  scrapLabel: string;
}) {
  return (
    <div className="mt-1 flex flex-col gap-1">
      <label className="flex items-center gap-2">
        <input
          type="radio"
          name={name}
          checked={value === "return_to_stock"}
          onChange={() => onChange("return_to_stock")}
        />
        {returnLabel}
      </label>
      <label className="flex items-center gap-2">
        <input
          type="radio"
          name={name}
          checked={value === "scrap"}
          onChange={() => onChange("scrap")}
        />
        {scrapLabel}
      </label>
    </div>
  );
}
