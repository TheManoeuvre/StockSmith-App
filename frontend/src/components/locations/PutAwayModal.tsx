import { qtyWithUnit } from "../../lib/format";
import { ErrorBanner } from "../common/ErrorBanner";
import { Modal } from "../common/Modal";
import { LocationPicker } from "./LocationPicker";
import { itemKey, usePutAway, type PutAwayItem } from "./usePutAway";

export type { PutAwayItem } from "./usePutAway";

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
  const { tree, plan, splits, nothingToAsk, rowsFor, setRows, leftOver, never, setNever, close, dismiss, put } =
    usePutAway(items, onClose);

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
          const left = leftOver(s);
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
