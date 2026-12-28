import { useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { stockTakesApi } from "../../api/stockTakes";
import type { CountSuggestion, SuggestedItem } from "../../api/types";
import { formatDayMonth } from "../../lib/format";
import { ErrorBanner } from "../common/ErrorBanner";

const PREVIEW = 4;
// A rough guess, shown as "about": walking to it, counting it and typing the figure.
const SECONDS_PER_ITEM = 20;

export const MAX_SIZE = 50;

/** One at a time up to 10, then in fives. */
export function smaller(n: number): number {
  return n > 10 ? Math.max(10, n - 5) : Math.max(1, n - 1);
}
export function bigger(n: number): number {
  return n >= 10 ? Math.min(MAX_SIZE, n + 5) : n + 1;
}

function reason(item: SuggestedItem, kind: CountSuggestion["kind"]): string {
  if (kind === "busy") {
    if (item.on_orders) return `${item.on_orders} on open orders`;
    const weeks = Number(item.weeks_of_supply);
    return weeks < 1 ? "runs out this week" : `runs out in ~${Math.round(weeks)} wk`;
  }
  if (kind === "upcoming") return item.next_due_at ? `due ${formatDayMonth(item.next_due_at)}` : "";
  if (item.never_counted) return "never counted";
  return item.days_overdue ? `${item.days_overdue} day${item.days_overdue === 1 ? "" : "s"} late` : "due today";
}

export function SuggestionCard({
  suggestion,
  size,
  onSize,
  onSkip,
}: {
  suggestion: CountSuggestion;
  size: number;
  onSize: (size: number) => void;
  onSkip: () => void;
}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [showAll, setShowAll] = useState(false);
  const { kind, items, stats } = suggestion;

  const start = useMutation({
    mutationFn: () =>
      stockTakesApi.create({
        include_materials: true,
        include_products: true,
        overdue_only: false,
        material_category_ids: [],
        product_category_ids: [],
        location_id: suggestion.location_id,
        selected_items: items.map(({ material_id, product_id, variant_id }) => ({ material_id, product_id, variant_id })),
      }),
    onSuccess: ({ stock_take }) => {
      queryClient.setQueryData(["stock-takes", stock_take.id], stock_take);
      queryClient.invalidateQueries({ queryKey: ["stock-takes"] });
      navigate({ to: "/stock-takes/$stockTakeId", params: { stockTakeId: String(stock_take.id) } });
    },
  });

  if (kind === "none") {
    return (
      <p className="rounded-xl border border-dashed border-slate-300 p-4 text-slate-600">
        Nothing to suggest. Add materials or products on your computer, or start a stock take there.
      </p>
    );
  }

  const count = `${items.length} item${items.length === 1 ? "" : "s"}`;
  const elsewhere = stats.still_due - items.length;
  const shown = showAll ? items : items.slice(0, PREVIEW);
  const [tag, title, sub] =
    kind === "due"
      ? ["Due for counting", suggestion.title, `${count} · about ${Math.ceil((items.length * SECONDS_PER_ITEM) / 60)} min`]
      : kind === "busy"
        ? ["Heavily used", `${count} worth checking`, "Nothing is due. These are being used the most."]
        : ["Coming up", count, "Nothing is due yet. These are next."];

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <span className="inline-block rounded-md bg-amber-100 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wide text-amber-800">
        {tag}
      </span>
      <h3 className="mt-2 text-lg font-semibold">{title}</h3>
      <p className="text-sm text-slate-500">{sub}</p>
      <ul className="mt-3 border-t border-slate-100">
        {shown.map((item) => (
          <li
            key={`${item.material_id}-${item.product_id}-${item.variant_id}`}
            className="flex justify-between gap-3 border-b border-slate-100 py-2 text-sm"
          >
            <span className="min-w-0">{item.name}</span>
            <span className="flex-none text-[13px] text-slate-500">{reason(item, kind)}</span>
          </li>
        ))}
      </ul>
      {items.length > PREVIEW && (
        <button type="button" onClick={() => setShowAll((v) => !v)} className="py-2 text-[13px] text-slate-500">
          {showAll ? "Show fewer" : `+ ${items.length - PREVIEW} more`}
        </button>
      )}
      {kind === "due" && elsewhere > 0 && (
        <p className="text-[13px] text-slate-500">
          {elsewhere} other item{elsewhere === 1 ? "" : "s"} due
        </p>
      )}
      <div className="my-3 flex items-center justify-between gap-3">
        <span className="text-sm">How many items</span>
        <span className="flex items-center gap-3">
          <button
            type="button"
            aria-label="Fewer items"
            disabled={size <= 1}
            onClick={() => onSize(smaller(size))}
            className="h-11 w-11 rounded-lg border border-slate-300 text-xl disabled:opacity-40"
          >
            −
          </button>
          <span className="w-7 text-center text-lg font-semibold tabular-nums">{size}</span>
          <button
            type="button"
            aria-label="More items"
            disabled={size >= MAX_SIZE}
            onClick={() => onSize(bigger(size))}
            className="h-11 w-11 rounded-lg border border-slate-300 text-xl disabled:opacity-40"
          >
            +
          </button>
        </span>
      </div>
      <ErrorBanner error={start.error} />
      <button
        type="button"
        disabled={start.isPending || items.length === 0}
        onClick={() => start.mutate()}
        className="w-full rounded-lg bg-slate-900 py-3.5 font-semibold text-white disabled:opacity-60"
      >
        {start.isPending ? "Starting…" : "Start counting"}
      </button>
      {suggestion.alternatives > 0 && (
        <button type="button" onClick={onSkip} className="mt-1 w-full py-2 text-sm font-semibold text-blue-700">
          Suggest something else
        </button>
      )}
    </div>
  );
}
