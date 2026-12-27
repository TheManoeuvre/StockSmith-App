import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { locationsApi, type ItemRef, type LocationRow, type StockLimit } from "../../api/locations";
import { displayQty, qtyWithUnit } from "../../lib/format";
import { pathLabel } from "../../lib/locations";
import { ErrorBanner } from "../common/ErrorBanner";
import { Modal } from "../common/Modal";
import { HelpLink } from "../help/HelpLink";
import { LocationPicker } from "./LocationPicker";
import { useInvalidateLocations } from "./useLocations";

/** How much of one item each location can hold, and where it is topped up from. */
export function LimitsList({
  item,
  itemName,
  unit,
  rows,
}: {
  item: ItemRef;
  itemName: string;
  unit: string;
  rows: LocationRow[];
}) {
  const { data } = useQuery({ queryKey: ["stock-limits", item], queryFn: () => locationsApi.limits(item) });
  const invalidate = useInvalidateLocations();
  const [editing, setEditing] = useState<StockLimit | "new" | null>(null);
  const remove = useMutation({ mutationFn: locationsApi.removeLimit, onSuccess: invalidate });
  if (!Array.isArray(data)) return null;

  return (
    <div className="flex flex-col gap-1.5 border-t border-slate-100 pt-2.5 text-[12.5px]">
      <div className="flex items-center gap-2">
        <span className="font-medium text-slate-500">Limits and top-ups</span>
        <HelpLink doc="locations" anchor="limits-and-top-ups" />
        <span className="flex-1" />
        <button onClick={() => setEditing("new")} className="text-blue-700 hover:underline">
          Set a limit
        </button>
      </div>
      {data.map((limit) => (
        <div key={limit.id} className="flex flex-wrap items-baseline gap-x-2">
          <span className="flex-1">
            <b className="font-medium">{pathLabel(limit.location_path)}</b> holds up to{" "}
            {qtyWithUnit(limit.max_qty, unit)}
            {limit.source_path && limit.top_up_at != null
              ? `, topped up from ${pathLabel(limit.source_path)} when down to ${qtyWithUnit(limit.top_up_at, unit)}`
              : ""}
          </span>
          <button onClick={() => setEditing(limit)} className="text-blue-700 hover:underline">
            Edit
          </button>
          <button onClick={() => remove.mutate(limit.id)} className="text-slate-500 hover:underline">
            Remove
          </button>
          {limit.warning && <p className="w-full text-amber-700">{limit.warning}</p>}
        </div>
      ))}
      <ErrorBanner error={remove.error} />
      {editing && (
        <LimitModal
          item={item}
          itemName={itemName}
          unit={unit}
          rows={rows}
          limit={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

function LimitModal({
  item,
  itemName,
  unit,
  rows,
  limit,
  onClose,
}: {
  item: ItemRef;
  itemName: string;
  unit: string;
  rows: LocationRow[];
  limit: StockLimit | null;
  onClose: () => void;
}) {
  const invalidate = useInvalidateLocations();
  const [location, setLocation] = useState<number | null>(limit?.location_id ?? null);
  const [max, setMax] = useState(limit ? displayQty(limit.max_qty) : "");
  const [source, setSource] = useState<number | null>(limit?.source_location_id ?? null);
  const [at, setAt] = useState(limit?.top_up_at != null ? displayQty(limit.top_up_at) : "");
  const archived = new Map(rows.filter((r) => r.archived).map((r) => [r.id, "archived"]));
  const save = useMutation({
    mutationFn: () =>
      locationsApi.setLimit(item, {
        location_id: location!,
        max_qty: max,
        top_up_at: source == null ? null : at || "0",
        source_location_id: source,
      }),
    onSuccess: () => {
      invalidate();
      onClose();
    },
  });
  const field = "w-28 rounded-md border border-slate-300 px-2 py-1.5 text-right text-sm tabular-nums";

  return (
    <Modal
      title={`Limit for ${itemName}`}
      onClose={onClose}
      footer={
        <>
          <button onClick={onClose} className="rounded-md border border-slate-300 px-3 py-1.5 text-sm">
            Cancel
          </button>
          <button
            onClick={() => save.mutate()}
            disabled={location == null || !max || save.isPending}
            className="rounded-md bg-slate-900 px-3 py-1.5 text-sm text-white disabled:opacity-50"
          >
            Save limit
          </button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        {limit ? (
          <p className="font-medium">{pathLabel(limit.location_path)}</p>
        ) : (
          <LocationPicker rows={rows} value={location} onChange={setLocation} disabled={archived} label="Location" />
        )}
        <label className="flex items-center gap-2">
          <span className="flex-1">Holds at most ({unit})</span>
          <input type="number" min="0" step="any" value={max} onChange={(e) => setMax(e.target.value)} className={field} />
        </label>
        <p className="text-slate-500">
          To be told when to refill it, choose where from. Leave this empty for a limit only.
        </p>
        <LocationPicker
          rows={rows}
          value={source}
          onChange={setSource}
          disabled={new Map([...archived, ...(location != null ? [[location, "this location"] as const] : [])])}
          placeholder="Don’t suggest top-ups"
          label="Top up from"
        />
        {source != null && (
          <>
            <label className="flex items-center gap-2">
              <span className="flex-1">Top up when down to ({unit})</span>
              <input type="number" min="0" step="any" placeholder="0" value={at} onChange={(e) => setAt(e.target.value)} className={field} />
            </label>
            <button onClick={() => setSource(null)} className="self-start text-blue-700 hover:underline">
              Stop suggesting top-ups
            </button>
          </>
        )}
        <ErrorBanner error={save.error} />
      </div>
    </Modal>
  );
}
