import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { locationsApi, type TopUp } from "../api/locations";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { HelpLink } from "../components/help/HelpLink";
import { useInvalidateLocations } from "../components/locations/useLocations";
import { displayQty, qtyWithUnit } from "../lib/format";
import { pathLabel } from "../lib/locations";

export const Route = createFileRoute("/top-ups")({ component: TopUpsPage });

export function TopUpsPage() {
  const { data, isLoading, error } = useQuery({ queryKey: ["top-ups"], queryFn: locationsApi.topUps });

  return (
    <div className="flex flex-col gap-3">
      <header className="flex items-center gap-2.5">
        <h1 className="text-xl font-semibold">Top-ups</h1>
        <HelpLink doc="locations" anchor="limits-and-top-ups" />
        <span className="flex-1" />
        <Link to="/locations" className="text-sm text-blue-700 hover:underline">
          Back to Locations
        </Link>
      </header>
      <ErrorBanner error={error} />
      {isLoading ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : !data?.length ? (
        <p className="rounded-lg bg-white p-4 text-sm text-slate-500 shadow-sm">
          Nothing needs topping up. To get suggestions here, open a material or product and use <b>Set a limit</b> under
          Stored in.
        </p>
      ) : (
        <ul className="rounded-lg bg-white shadow-sm">
          {data.map((t) => (
            <Row key={`${t.to_location_id}-${t.material_id}-${t.product_id}-${t.variant_id}`} topUp={t} />
          ))}
        </ul>
      )}
      <Surplus />
    </div>
  );
}

/** Stock set aside for orders that no longer want it, e.g. after a cancellation. */
function Surplus() {
  const { data } = useQuery({ queryKey: ["awaiting-surplus"], queryFn: locationsApi.awaitingSurplus });
  if (!Array.isArray(data) || data.length === 0) return null;
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-base font-semibold">No longer needed in Awaiting Orders</h2>
      <ul className="rounded-lg bg-white shadow-sm">
        {data.map((s) => (
          <li key={`${s.material_id}-${s.product_id}-${s.variant_id}`} className="flex items-center gap-3 border-b border-slate-100 p-3 text-sm last:border-0">
            <span className="flex-1">
              <b className="font-medium">{s.name}</b> · {qtyWithUnit(s.qty, s.unit)}
            </span>
            <Link to="/locations" search={{ loc: s.location_id }} className="text-blue-700 hover:underline">
              Move it out
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Row({ topUp: t }: { topUp: TopUp }) {
  const invalidate = useInvalidateLocations();
  // Null until edited, so the suggestion stays current when the list reloads.
  const [typed, setTyped] = useState<string | null>(null);
  const qty = typed ?? displayQty(t.qty);
  const ref = { material_id: t.material_id, product_id: t.product_id, variant_id: t.variant_id };
  // Ticked every time, so muting something is always a deliberate act.
  const [remind, setRemind] = useState(true);
  const skip = useMutation({
    mutationFn: () => locationsApi.skipTopUp(ref, t.to_location_id, remind),
    onSuccess: invalidate,
  });
  const unskip = useMutation({
    mutationFn: () => locationsApi.unskipTopUp(ref, t.to_location_id),
    onSuccess: invalidate,
  });
  const move = useMutation({
    mutationFn: () =>
      locationsApi.moveItem(
        ref,
        t.from_location_id,
        t.to_location_id,
        qty,
      ),
    onSuccess: () => {
      setTyped(null);
      invalidate();
    },
  });

  return (
    <li className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-3 text-sm last:border-0">
      <div className="min-w-0 flex-1">
        <p className="font-medium">{t.name}</p>
        <p className="text-slate-500">
          {pathLabel(t.from_path)} → {pathLabel(t.to_path)} · has {displayQty(t.held)} of{" "}
          {qtyWithUnit(t.max_qty, t.unit)}
        </p>
      </div>
      <input
        aria-label={`How much of ${t.name} to move`}
        type="number"
        min="0"
        step="any"
        value={qty}
        onChange={(e) => setTyped(e.target.value)}
        className="w-24 rounded-md border border-slate-300 px-2 py-1.5 text-right tabular-nums"
      />
      <span className="w-10 text-slate-400">{t.unit}</span>
      <button
        onClick={() => move.mutate()}
        disabled={move.isPending || !(Number(qty) > 0)}
        className="rounded-md bg-slate-900 px-3 py-1.5 text-white disabled:opacity-50"
      >
        Moved
      </button>
      <div className="flex w-full items-center justify-end gap-3 text-xs text-slate-500">
        {t.muted ? (
          <>
            <span>{t.muted === "today" ? "Skipped until tomorrow" : "Muted until something changes"}</span>
            <button onClick={() => unskip.mutate()} className="text-blue-700 hover:underline">
              Undo skip
            </button>
          </>
        ) : (
          <>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={remind} onChange={(e) => setRemind(e.target.checked)} />
              Remind me again
            </label>
            <button onClick={() => skip.mutate()} disabled={skip.isPending} className="text-blue-700 hover:underline">
              Skip
            </button>
          </>
        )}
      </div>
      {(move.error ?? skip.error ?? unskip.error) && (
        <div className="w-full">
          <ErrorBanner error={move.error ?? skip.error ?? unskip.error} />
        </div>
      )}
    </li>
  );
}
