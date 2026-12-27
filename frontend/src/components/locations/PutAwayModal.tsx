import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { locationsApi, type ItemRef, type Split } from "../../api/locations";
import { displayQty, qtyWithUnit } from "../../lib/format";
import { ErrorBanner } from "../common/ErrorBanner";
import { Modal } from "../common/Modal";
import { LocationPicker } from "./LocationPicker";
import { useInvalidateLocations, useLocationTree } from "./useLocations";

export interface PutAwayItem {
  ref: ItemRef;
  name: string;
  /** How much just arrived or was built. */
  qty: number;
  /** A build, so what it claimed for orders can be looked up. */
  buildId?: number;
  /** How much of it is already known to be for orders. */
  forOrders?: number;
}

const WHY = { awaiting: "For waiting orders", usual: "Usual place", overflow: "Overflow" } as const;

interface Row {
  location_id: number | null;
  qty: string;
  why: string;
}

const arrival = (i: PutAwayItem) => ({
  ...i.ref,
  qty: String(i.qty),
  build_id: i.buildId ?? null,
  for_orders: i.forOrders == null ? null : String(i.forOrders),
});

const itemKey = (r: ItemRef) => `${r.material_id ?? ""}-${r.product_id ?? ""}-${r.variant_id ?? ""}`;

/**
 * Shows where new stock should go and waits for it to be confirmed: waiting orders first, then
 * the usual place up to its limit, then overflow (docs/plan-location-top-ups.md). Every row can
 * be changed. Closes itself when there is nothing to ask.
 */
export function PutAwayModal({
  title,
  items,
  onClose,
}: {
  title: string;
  items: PutAwayItem[];
  onClose: () => void;
}) {
  const invalidate = useInvalidateLocations();
  const queryClient = useQueryClient();
  const { data: tree } = useLocationTree();
  const plan = useQuery({
    // Opened straight after stock changed, so never answer from a cache.
    queryKey: ["split-preview", items.map(arrival)],
    queryFn: async () => {
      const splits = await locationsApi.previewSplit(items.map(arrival));
      // Awaiting Orders may have just been made, and the pickers need to know it.
      await queryClient.invalidateQueries({ queryKey: ["locations"] });
      return splits;
    },
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const splits = Array.isArray(plan.data) ? plan.data.filter((s) => s.ask) : null;
  const nothingToAsk = splits != null && splits.length === 0;

  useEffect(() => {
    if (nothingToAsk) onClose();
  }, [nothingToAsk, onClose]);

  const [edited, setEdited] = useState<Record<string, Row[]>>({});
  const [never, setNever] = useState<Record<string, boolean>>({});

  const rowsFor = (s: Split): Row[] =>
    edited[itemKey(s)] ??
    s.rows.map((r) => ({ location_id: r.location_id, qty: displayQty(r.qty), why: WHY[r.kind] }));
  const setRows = (s: Split, rows: Row[]) => setEdited((e) => ({ ...e, [itemKey(s)]: rows }));

  const saveNever = async () => {
    for (const s of splits ?? []) {
      if (never[itemKey(s)]) {
        await locationsApi.setAskToPutAway(
          { material_id: s.material_id, product_id: s.product_id, variant_id: s.variant_id },
          false,
        );
      }
    }
  };
  const done = () => {
    invalidate();
    onClose();
  };
  // "Not now", Escape and the close button all keep a ticked "don't ask": it was a clear answer.
  const dismiss = useMutation({ mutationFn: saveNever, onSuccess: done });
  const close = () => (Object.values(never).some(Boolean) ? dismiss.mutate() : onClose());
  const put = useMutation({
    mutationFn: async () => {
      await saveNever();
      const chosen = (splits ?? [])
        .filter((s) => !never[itemKey(s)])
        .map((s) => {
          const original = items.find((i) => itemKey(i.ref) === itemKey(s))!;
          return {
            ...arrival(original),
            rows: rowsFor(s)
              .filter((r) => r.location_id != null)
              .map((r) => ({ location_id: r.location_id!, qty: r.qty || "0" })),
          };
        })
        // Nothing chosen means leave it as it is, not move it out.
        .filter((i) => i.rows.length > 0);
      if (chosen.length) await locationsApi.applySplit(chosen);
    },
    onSuccess: done,
  });

  if (plan.error) {
    return (
      <Modal title={title} onClose={onClose}>
        <ErrorBanner error={plan.error} />
      </Modal>
    );
  }
  if (!splits || nothingToAsk) return null;

  const archived = new Map((tree?.locations ?? []).filter((l) => l.archived).map((l) => [l.id, "archived"]));

  return (
    <Modal
      title={title}
      subtitle="Check where each of these goes, then confirm. Change anything that isn’t what you did."
      maxWidth="max-w-xl"
      onClose={close}
      footer={
        <>
          <button onClick={close} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm">
            Not now
          </button>
          <button
            onClick={() => put.mutate()}
            disabled={put.isPending}
            className="rounded-md bg-slate-900 px-3 py-1.5 text-sm text-white disabled:opacity-50"
          >
            Put away
          </button>
        </>
      }
    >
      <ul className="flex flex-col gap-3">
        {splits.map((s) => {
          const key = itemKey(s);
          const rows = rowsFor(s);
          const left = Number(s.qty) - rows.reduce((sum, r) => sum + (r.location_id != null ? Number(r.qty) || 0 : 0), 0);
          return (
            <li key={key} className="flex flex-col gap-1.5 border-b border-slate-100 pb-3 last:border-0">
              <p className="text-sm">
                <b className="font-medium">{s.name}</b>{" "}
                <span className="text-slate-500">· {qtyWithUnit(s.qty, s.unit)} to put away</span>
              </p>
              {rows.map((row, n) => (
                <div key={n} className="flex items-center gap-2">
                  <span className="w-32 flex-none text-xs text-slate-500">{row.why}</span>
                  <div className="flex-1">
                    <LocationPicker
                      rows={tree?.locations ?? []}
                      value={never[key] ? null : row.location_id}
                      onChange={(id) => setRows(s, rows.map((r, i) => (i === n ? { ...r, location_id: id } : r)))}
                      disabled={archived}
                      placeholder="Choose a location"
                      label={`Where ${s.name} goes${rows.length > 1 ? ` (${n + 1})` : ""}`}
                    />
                  </div>
                  <input
                    aria-label={`How much of ${s.name}${rows.length > 1 ? ` (${n + 1})` : ""}`}
                    type="number"
                    min="0"
                    step="any"
                    disabled={never[key]}
                    value={row.qty}
                    onChange={(e) => setRows(s, rows.map((r, i) => (i === n ? { ...r, qty: e.target.value } : r)))}
                    className="w-24 rounded-md border border-slate-300 px-2 py-1.5 text-right text-sm tabular-nums"
                  />
                </div>
              ))}
              <div className="flex items-center gap-3 text-xs">
                <button
                  onClick={() => setRows(s, [...rows, { location_id: null, qty: left > 0 ? String(left) : "", why: "" }])}
                  className="text-blue-700 hover:underline"
                >
                  Add another place
                </button>
                {left > 0 && <span className="text-slate-500">{qtyWithUnit(String(left), s.unit)} left unassigned</span>}
                {left < 0 && <span className="text-amber-700">That is more than there is to put away</span>}
              </div>
              {/* Only for items with no place: one that is kept somewhere is clearly being tracked. */}
              {s.unplaced_item && !s.rows.some((r) => r.kind === "awaiting") && (
                <label className="flex items-center gap-2 text-xs text-slate-500">
                  <input
                    type="checkbox"
                    checked={never[key] ?? false}
                    onChange={(e) => setNever((v) => ({ ...v, [key]: e.target.checked }))}
                  />
                  Don’t ask about {s.name} again
                </label>
              )}
            </li>
          );
        })}
      </ul>
      <ErrorBanner error={put.error ?? dismiss.error} />
    </Modal>
  );
}
