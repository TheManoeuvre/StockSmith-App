import { useState } from "react";
import type { LocationRow, Split } from "../../api/locations";
import { qtyWithUnit } from "../../lib/format";
import { buildTree, pathLabel, pathNames, type TreeNode } from "../../lib/locations";
import { ErrorBanner } from "../common/ErrorBanner";
import { itemKey, usePutAway, type PutAwayItem, type PutAwayOutcome } from "../locations/usePutAway";
import { Screen } from "./Screen";

const BACK = "flex h-11 items-center text-[15px] font-semibold text-blue-700";
const PRIMARY = "h-[52px] w-full rounded-xl bg-slate-900 text-base font-semibold text-white disabled:opacity-50";
const LINK = "h-11 text-sm font-semibold text-blue-700";

/** Where a delivery just received should go: the computer's put-away dialog, sized for touch. */
export function PhonePutAway({ items, onClose }: { items: PutAwayItem[]; onClose: (o: PutAwayOutcome) => void }) {
  const { tree, plan, splits, nothingToAsk, rowsFor, setRows, leftOver, never, setNever, close, dismiss, put } =
    usePutAway(items, onClose);
  const [picking, setPicking] = useState<{ split: Split; index: number }>();
  const locations = tree?.locations ?? [];

  if (picking) {
    const { split, index } = picking;
    return (
      <Chooser
        locations={locations}
        onBack={() => setPicking(undefined)}
        onChoose={(id) => {
          setRows(
            split,
            rowsFor(split).map((r, i) => (i === index ? { ...r, location_id: id } : r)),
          );
          setPicking(undefined);
        }}
      />
    );
  }

  const ready = splits != null && !nothingToAsk;
  const over = !!splits?.some((s) => !never[itemKey(s)] && leftOver(s) < 0);
  return (
    <Screen
      header={
        <div className="py-2">
          <h1 className="text-xl font-semibold">Put it away</h1>
          <p className="text-[13px] text-slate-600">Delivery recorded. Check where it goes.</p>
        </div>
      }
      footer={
        <>
          {ready && (
            <button type="button" className={PRIMARY} disabled={put.isPending || over} onClick={() => put.mutate()}>
              {put.isPending ? "Saving…" : "Put away"}
            </button>
          )}
          <button type="button" className={`w-full ${LINK}`} disabled={dismiss.isPending} onClick={close}>
            Not now
          </button>
        </>
      }
    >
      <ErrorBanner error={plan.error ?? put.error ?? dismiss.error} />
      {!ready && !plan.error && <p className="text-slate-500">Loading…</p>}
      {ready && (
        <ul className="flex flex-col gap-3">
          {splits.map((s) => {
            const key = itemKey(s);
            const rows = rowsFor(s);
            const left = leftOver(s);
            return (
              <li key={key} aria-label={s.name} className="rounded-xl border border-slate-200 bg-white p-3">
                <span className="block text-[15px] font-semibold break-words">{s.name}</span>
                <span className="block text-[13px] text-slate-600">{qtyWithUnit(s.qty, s.unit)} to put away</span>
                {rows.map((row, n) => {
                  const which = rows.length > 1 ? ` (${n + 1})` : "";
                  return (
                    <div key={n} className="mt-3">
                      <span className="mb-1 block text-xs font-semibold text-slate-500">
                        {s.unplaced_item && row.location_id == null ? "No usual place yet" : row.why || "Also"}
                      </span>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          aria-label={`Where ${s.name} goes${which}`}
                          disabled={never[key]}
                          onClick={() => setPicking({ split: s, index: n })}
                          className="flex min-h-12 min-w-0 flex-1 items-center justify-between gap-2 rounded-xl border border-slate-300 px-3 text-left text-[15px] disabled:opacity-50"
                        >
                          <span className="min-w-0 break-words">
                            {row.location_id != null
                              ? pathLabel(pathNames(locations, row.location_id))
                              : "Choose a location"}
                          </span>
                          <span aria-hidden="true">›</span>
                        </button>
                        <input
                          type="text"
                          inputMode="decimal"
                          aria-label={`How much of ${s.name}${which}`}
                          disabled={never[key]}
                          value={row.qty}
                          onFocus={(e) => e.target.select()}
                          onChange={(e) => {
                            const qty = e.target.value.replace(",", ".");
                            setRows(
                              s,
                              rows.map((r, i) => (i === n ? { ...r, qty } : r)),
                            );
                          }}
                          className="h-12 w-20 rounded-xl border border-slate-300 text-center text-lg font-semibold disabled:opacity-50"
                        />
                      </div>
                    </div>
                  );
                })}
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    className={LINK}
                    disabled={never[key]}
                    onClick={() =>
                      setRows(s, [...rows, { location_id: null, qty: left > 0 ? String(left) : "", why: "" }])
                    }
                  >
                    Add another place
                  </button>
                  <span
                    className={`text-[13px] font-semibold ${left === 0 ? "text-green-800" : left > 0 ? "text-amber-800" : "text-red-700"}`}
                  >
                    {left === 0
                      ? "✓ All placed"
                      : left > 0
                        ? `${qtyWithUnit(String(left), s.unit)} left unassigned`
                        : `${qtyWithUnit(String(-left), s.unit)} too many`}
                  </span>
                </div>
                {/* Only for items with no place: one that is kept somewhere is clearly being tracked. */}
                {s.unplaced_item && !s.rows.some((r) => r.kind === "awaiting") && (
                  <label className="flex min-h-11 items-center gap-2 text-[13px] text-slate-600">
                    <input
                      type="checkbox"
                      className="h-5 w-5"
                      checked={never[key] ?? false}
                      onChange={(e) => setNever((v) => ({ ...v, [key]: e.target.checked }))}
                    />
                    Don’t ask about this again
                  </label>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Screen>
  );
}

function flatten(nodes: TreeNode[]): LocationRow[] {
  return nodes.flatMap((n) => [n.row, ...flatten(n.children)]);
}

/** Every live location in walk order, searchable by any part of its path. */
function Chooser({
  locations,
  onBack,
  onChoose,
}: {
  locations: LocationRow[];
  onBack: () => void;
  onChoose: (id: number) => void;
}) {
  const [search, setSearch] = useState("");
  const needle = search.trim().toLowerCase();
  const found = flatten(buildTree(locations, false))
    .map((row) => ({ row, path: pathNames(locations, row.id) }))
    .filter(({ row, path }) => `${path.join(" ")} ${row.code}`.toLowerCase().includes(needle));
  return (
    <Screen
      header={
        <>
          <button type="button" className={BACK} onClick={onBack}>
            ‹ Back
          </button>
          <h1 className="mb-3 text-xl font-semibold">Choose a location</h1>
          <input
            type="search"
            aria-label="Search locations"
            placeholder="Search locations"
            className="h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-base"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </>
      }
    >
      <ul className="flex flex-col gap-2">
        {found.map(({ row, path }) => (
          <li key={row.id}>
            <button
              type="button"
              onClick={() => onChoose(row.id)}
              className="min-h-[52px] w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-left"
            >
              <span className="block text-[15px] font-semibold break-words">{row.name}</span>
              {path.length > 1 && (
                <span className="block text-[13px] text-slate-600">{pathLabel(path.slice(0, -1))}</span>
              )}
            </button>
          </li>
        ))}
      </ul>
      {found.length === 0 && (
        <p className="py-6 text-center text-slate-500">
          {needle ? "No locations match." : "No locations yet. Add them on your computer."}
        </p>
      )}
    </Screen>
  );
}
