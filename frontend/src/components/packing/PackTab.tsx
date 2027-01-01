import type { Order } from "../../api/types";
import { useQuery } from "@tanstack/react-query";
import { packingApi } from "../../api/packing";
import { formatDayMonth } from "../../lib/format";
import { ErrorBanner } from "../common/ErrorBanner";
import { PersonalisationText } from "../orders/PersonalisationText";
import { PackLines } from "./PackLines";
import { usePacking } from "./usePacking";

/** The order panel's Pack tab: which box, and what goes in it. */
export function PackTab({ order }: { order: Order }) {
  const { data, error } = useQuery({
    queryKey: ["orders", "pack-list", order.id],
    queryFn: () => packingApi.list([order.id]),
  });
  const { printList, sheet, error: printError } = usePacking();
  if (error) return <ErrorBanner error={error} />;
  if (!data) return <p className="text-sm text-slate-500">Loading…</p>;
  const entry = data.orders[0];
  if (!entry) {
    return <p className="text-sm text-amber-700">{data.problems.join(" ") || "Nothing left to pack."}</p>;
  }
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[12.5px] text-slate-500">
          {entry.due ? `Ship by ${formatDayMonth(entry.due)}` : "No ship-by date"}
          {entry.shipping_profile_name && ` · ${entry.shipping_profile_name}`}
        </p>
        <button
          type="button"
          disabled={printList.isPending}
          onClick={() => printList.mutate({ ids: [order.id], mode: "pages" })}
          className="rounded border border-slate-300 px-3 py-1.5 text-sm"
        >
          Print pack page
        </button>
      </div>
      <ErrorBanner error={printError} />
      {entry.box && (
        <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5">
          <div className="text-xs text-slate-600">Use this box</div>
          <div className="text-base font-bold">{entry.box}</div>
        </div>
      )}
      <PackLines
        key={order.id}
        lines={entry.lines}
        personalisation={(text) => <PersonalisationText text={text} />}
      />
      {sheet}
    </div>
  );
}
