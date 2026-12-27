import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ordersApi } from "../../api/orders";
import type { OrderLine } from "../../api/types";
import { buildTargetLabel } from "../../lib/personalisation";
import { ErrorBanner } from "../common/ErrorBanner";
import { Modal } from "../common/Modal";
import { invalidateAfterLineChange } from "./lineQueries";

type Action = "move" | "stock" | "write_off";

/** What to do with personalised units being taken off an order line. */
export function ReleaseCustomDialog({ line, onClose }: { line: OrderLine; onClose: () => void }) {
  const queryClient = useQueryClient();
  const { data: targets, error: targetsError } = useQuery({
    queryKey: ["build-targets", line.product_id, line.variant_id],
    queryFn: () => ordersApi.buildTargets(line.product_id!, line.variant_id),
    gcTime: 0,
  });
  const others = (targets ?? []).filter((t) => t.line_id !== line.id);
  const [action, setAction] = useState<Action | null>(null);
  const [targetId, setTargetId] = useState<number | "">("");
  const [typed, setTyped] = useState<string | null>(null);
  const target = others.find((t) => t.line_id === targetId);
  const max = action === "move" && target ? Math.min(line.custom_qty, target.shortfall) : line.custom_qty;
  const qty = typed ?? String(max);
  const n = Number(qty);

  const mutation = useMutation({
    mutationFn: () =>
      action === "move"
        ? ordersApi.reassign(line.id, Number(targetId), n)
        : ordersApi.unassignLine(line.id, n, action === "stock"),
    onSuccess: () => {
      invalidateAfterLineChange(queryClient);
      onClose();
    },
  });
  const valid = action != null && Number.isInteger(n) && n > 0 && n <= max && (action !== "move" || target != null);

  const option = (value: Action, label: string, hint: string, disabled = false) => (
    <label className={`flex items-start gap-2 ${disabled ? "opacity-50" : ""}`}>
      <input
        type="radio"
        name="release-action"
        className="mt-1"
        disabled={disabled}
        checked={action === value}
        onChange={() => {
          setAction(value);
          setTyped(null);
        }}
      />
      <span>
        {label}
        <span className="block text-xs text-slate-500">{hint}</span>
      </span>
    </label>
  );

  return (
    <Modal
      title="Unassign personalised units"
      onClose={onClose}
      footer={
        <>
          <button onClick={onClose} className="rounded border border-slate-300 px-3 py-1.5 text-sm">
            Cancel
          </button>
          <button
            onClick={() => mutation.mutate()}
            disabled={!valid || mutation.isPending}
            className="rounded bg-blue-600 px-3 py-1.5 text-sm text-white disabled:opacity-50"
          >
            Confirm
          </button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p>This order has {line.custom_qty} personalised unit(s) reserved. What should happen to them?</p>
        {option(
          "move",
          "Move to another order",
          others.length ? "To another order waiting for the same item." : "No other order is waiting for this item.",
          others.length === 0,
        )}
        {action === "move" && (
          <select
            aria-label="Order to move to"
            className="rounded border border-slate-300 px-2 py-1"
            value={targetId}
            onChange={(e) => setTargetId(Number(e.target.value))}
          >
            <option value="" disabled>
              Select order…
            </option>
            {others.map((t) => (
              <option key={t.line_id} value={t.line_id}>
                {buildTargetLabel(t)}
              </option>
            ))}
          </select>
        )}
        {line.personalisation !== "required" &&
          option("stock", "Return to blank stock", "Only if it hasn't actually been personalised.")}
        {option("write_off", "Write off", "Removed from stock, with a note in the stock history.")}
        <label className="flex flex-col gap-1">
          Qty
          <input
            type="number"
            min={1}
            max={max}
            step={1}
            value={qty}
            onChange={(e) => setTyped(e.target.value)}
            className="rounded border border-slate-300 px-2 py-1"
          />
        </label>
        <ErrorBanner error={targetsError ?? mutation.error} />
      </div>
    </Modal>
  );
}
