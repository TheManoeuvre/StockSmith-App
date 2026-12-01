import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { purchasesApi, type CarrierHint } from "../../api/purchases";
import type { Purchase } from "../../api/types";
import { ErrorBanner } from "../common/ErrorBanner";

/**
 * The parcels the supplier has sent for this order. Each saves straight away rather than
 * waiting for the footer Save, because a tracking number is something you paste in the
 * moment the dispatch email arrives, not part of editing the order.
 *
 * "Delivered" is not something you set here: a number turns delivered when a delivery is
 * recorded against it (see ReceiveDialog), and goes back to awaiting if that delivery is undone.
 *
 * The carrier is pre-filled as you type the number: first what you chose last time for this
 * supplier and this kind of number, otherwise an estimate from the number's format. It is only
 * ever a default — typing in the carrier box takes over and stops further guessing.
 */

// Suggestions only — the carrier field is free text, so this list never limits anyone.
// UK-centric because that is where it was written; other markets just type theirs.
const CARRIER_SUGGESTIONS = ["Royal Mail", "Parcelforce", "DPD", "Evri", "DHL", "UPS", "FedEx", "Yodel"];

export function TrackingNumbersPanel({ purchase, onChanged }: { purchase: Purchase; onChanged: () => void }) {
  const [number, setNumber] = useState("");
  const [carrier, setCarrier] = useState("");
  const [hint, setHint] = useState<CarrierHint | null>(null);
  // Set once the user types a carrier themselves; a late-arriving guess must never overwrite it.
  const carrierTouched = useRef(false);

  useEffect(() => {
    if (carrierTouched.current) return;
    const typed = number.trim();
    if (typed.length < 8) {
      setCarrier("");
      setHint(null);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(() => {
      purchasesApi
        .carrierHint(typed, purchase.supplier_id)
        .then((h) => {
          if (cancelled || carrierTouched.current) return;
          setCarrier(h.carrier ?? "");
          setHint(h.carrier ? h : null);
        })
        .catch(() => {
          // A guess is a convenience; failing to get one must never get in the way of saving.
        });
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [number, purchase.supplier_id]);

  const add = useMutation({
    mutationFn: () =>
      purchasesApi.addTrackingNumber(purchase.id, { tracking_number: number, carrier: carrier || null }),
    onSuccess: () => {
      carrierTouched.current = false;
      setNumber("");
      setCarrier("");
      setHint(null);
      onChanged();
    },
  });
  const remove = useMutation({
    mutationFn: (trackingId: number) => purchasesApi.removeTrackingNumber(purchase.id, trackingId),
    onSuccess: onChanged,
  });

  const submit = () => {
    if (number.trim()) add.mutate();
  };

  return (
    <div className="flex flex-col gap-2 rounded bg-white p-4 shadow-sm">
      <h2 className="text-sm font-semibold">Tracking numbers</h2>

      {purchase.tracking_numbers.length === 0 ? (
        <p className="text-sm text-slate-500">
          No tracking numbers yet. Add one when the supplier sends it, then pick it when you record the delivery.
        </p>
      ) : (
        <ul className="flex flex-col gap-1">
          {purchase.tracking_numbers.map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-2 text-sm">
              <span className="min-w-0 truncate">
                <span className="font-mono">{t.tracking_number}</span>
                {t.carrier && <span className="ml-2 text-slate-500">{t.carrier}</span>}
              </span>
              <span className="flex shrink-0 items-center gap-2">
                <span
                  className={`rounded-full px-2 py-0.5 text-xs ${
                    t.delivered_at ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-800"
                  }`}
                >
                  {t.delivered_at ? `Delivered ${t.delivered_at.slice(0, 10)}` : "Awaiting"}
                </span>
                <button
                  type="button"
                  disabled={remove.isPending || t.delivered_at !== null}
                  title={t.delivered_at ? "Undo the delivery first to remove this" : undefined}
                  aria-label={`Remove tracking number ${t.tracking_number}`}
                  onClick={() => remove.mutate(t.id)}
                  className="rounded border border-slate-300 px-2 py-0.5 text-xs disabled:opacity-50"
                >
                  Remove
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <input
          aria-label="Tracking number"
          className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 font-mono text-sm"
          placeholder="Tracking number"
          value={number}
          onChange={(e) => setNumber(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              submit();
            }
          }}
        />
        <input
          aria-label="Carrier"
          list="tracking-carriers"
          className="w-36 rounded border border-slate-300 px-2 py-1 text-sm"
          placeholder="Carrier (optional)"
          value={carrier}
          onChange={(e) => {
            carrierTouched.current = true;
            setHint(null);
            setCarrier(e.target.value);
          }}
        />
        <datalist id="tracking-carriers">
          {CARRIER_SUGGESTIONS.map((c) => (
            <option key={c} value={c} />
          ))}
        </datalist>
        <button
          type="button"
          onClick={submit}
          disabled={!number.trim() || add.isPending}
          className="rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-50"
        >
          Add
        </button>
      </div>
      {hint && (
        <p className="text-xs text-slate-500">
          {hint.source === "history"
            ? `Carrier matches your last similar number from this supplier — change it if it's wrong.`
            : `Carrier estimated from the number's format — change it if it's wrong.`}
        </p>
      )}
      <ErrorBanner error={add.error ?? remove.error} />
    </div>
  );
}
