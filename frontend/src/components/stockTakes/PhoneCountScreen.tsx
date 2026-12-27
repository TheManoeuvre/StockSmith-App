import { Link } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { stockTakesApi } from "../../api/stockTakes";
import type { StockTakeDetail, StockTakeLine } from "../../api/types";
import { displayQty, roundQty, wholeNumberStepFor } from "../../lib/format";
import { countedInGroup, groupLabel, groupLines } from "./groupLines";

// Long enough to finish typing a number, short enough that locking the phone rarely beats it.
const SAVE_DELAY_MS = 800;

type RowState = "saving" | "saved" | { error: string };

/** How a count compares with what was expected: a tick, or how far over or under. */
function Difference({ counted, expected }: { counted: string; expected: string }) {
  if (counted === "") return null;
  const diff = Math.round((Number(counted) - Number(expected)) * 10000) / 10000;
  if (diff === 0) return <span role="img" aria-label="Matches expected" className="text-lg font-bold text-green-600">✓</span>;
  const amount = displayQty(Math.abs(diff));
  return (
    <span role="img" aria-label={`${amount} ${diff > 0 ? "more" : "fewer"} than expected`} className="text-[13px] font-semibold tabular-nums text-amber-700">
      {diff > 0 ? "▲" : "▼"} {amount}
    </span>
  );
}

function asTyped(line: StockTakeLine): string {
  return line.counted_qty === null ? "" : roundQty(line.counted_qty, line.unit);
}

/**
 * Counting while walking the shelves: one scrolling list, the expected figure, and a box to
 * type in. Each count saves on its own, because a phone can lock or drop the page at any
 * moment. Starting, approving and abandoning a take stay on the computer.
 */
export function PhoneCountScreen({ take }: { take: StockTakeDetail }) {
  const queryClient = useQueryClient();
  // Only what has been typed and not yet saved; everything else shows the server's figure.
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [states, setStates] = useState<Record<number, RowState>>({});
  const draftsRef = useRef(drafts);
  draftsRef.current = drafts;
  const linesRef = useRef(take.lines);
  linesRef.current = take.lines;
  const timers = useRef(new Map<number, number>());
  // Saves run one at a time, so an earlier reply can never overwrite a later count.
  const queue = useRef<Promise<void>>(Promise.resolve());

  const save = useCallback(
    (lineId: number) => {
      window.clearTimeout(timers.current.get(lineId));
      timers.current.delete(lineId);
      queue.current = queue.current.then(async () => {
        const typed = draftsRef.current[lineId];
        const line = linesRef.current.find((l) => l.id === lineId);
        if (typed === undefined || !line) return;
        const forget = () =>
          setDrafts((prev) => {
            // Typed again while this was saving: keep it for the next save.
            if (prev[lineId] !== typed) return prev;
            const { [lineId]: _, ...rest } = prev;
            draftsRef.current = rest;
            return rest;
          });
        if (typed === asTyped(line)) return forget();
        setStates((prev) => ({ ...prev, [lineId]: "saving" }));
        try {
          const updated = await stockTakesApi.setLineCount(
            take.id,
            lineId,
            typed.trim() === "" ? null : typed.trim(),
            line.notes,
          );
          linesRef.current = updated.lines;
          queryClient.setQueryData(["stock-takes", take.id], updated);
          forget();
          setStates((prev) => ({ ...prev, [lineId]: "saved" }));
        } catch (error) {
          // A TypeError is the browser's "the request never got there".
          const message = error instanceof TypeError ? "Can't reach your computer." : (error as Error).message;
          setStates((prev) => ({ ...prev, [lineId]: { error: message } }));
        }
      });
    },
    [queryClient, take.id],
  );

  const type = (lineId: number, value: string) => {
    draftsRef.current = { ...draftsRef.current, [lineId]: value };
    setDrafts(draftsRef.current);
    window.clearTimeout(timers.current.get(lineId));
    timers.current.set(lineId, window.setTimeout(() => save(lineId), SAVE_DELAY_MS));
  };

  // Locking the phone, switching app or leaving the screen saves whatever is still waiting.
  useEffect(() => {
    const flush = () => Object.keys(draftsRef.current).forEach((id) => save(Number(id)));
    document.addEventListener("visibilitychange", flush);
    window.addEventListener("pagehide", flush);
    return () => {
      document.removeEventListener("visibilitychange", flush);
      window.removeEventListener("pagehide", flush);
      flush();
      queryClient.invalidateQueries({ queryKey: ["stock-takes"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    };
  }, [save, queryClient]);

  const nextBox = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter") return;
    const boxes = [...document.querySelectorAll<HTMLInputElement>("[data-count-box]")];
    const next = boxes[boxes.indexOf(e.currentTarget) + 1];
    if (next) next.focus();
    else e.currentTarget.blur();
  };

  const groups = useMemo(() => groupLines(take.lines), [take.lines]);
  const values: Record<number, string> = Object.fromEntries(
    take.lines.map((l) => [l.id, drafts[l.id] ?? asTyped(l)]),
  );
  const counted = take.lines.filter((l) => values[l.id] !== "" && typeof states[l.id] !== "object").length;

  const unsaved = take.lines.filter((l) => typeof states[l.id] === "object").length;
  const saving = !unsaved && Object.keys(drafts).length > 0;
  const allDone = take.lines.length > 0 && counted === take.lines.length;

  return (
    <div role="dialog" aria-modal="true" aria-label={`Stock take #${take.id}`} className="fixed inset-0 z-40 flex flex-col bg-white">
      <header className={`flex-none border-b px-4 pb-3 pt-4 ${allDone ? "border-green-700 bg-green-600 text-white" : "border-slate-200"}`}>
        <div className="flex items-center justify-between gap-3">
          <Link to="/" className={`-ml-2 px-2 py-1 text-base ${allDone ? "text-white" : "text-blue-700"}`}>
            ‹ Back
          </Link>
          <div className="text-center">
            <h1 className="text-base font-semibold">Stock take #{take.id}</h1>
            {/* One status for the whole list, always taking its line, so no row changes height. */}
            <p aria-live="polite" className={`h-4 text-xs ${unsaved ? "font-semibold text-red-700" : allDone ? "text-green-50" : "text-slate-500"}`}>
              {unsaved ? `${unsaved} not saved` : saving ? "Saving…" : Object.keys(states).length ? "All saved" : ""}
            </p>
          </div>
          <span className={`text-sm tabular-nums ${allDone ? "text-white" : "text-slate-500"}`}>
            {counted} of {take.lines.length}
          </span>
        </div>
        <div className={`mt-2 h-1.5 overflow-hidden rounded-full ${allDone ? "bg-green-800" : "bg-slate-200"}`}>
          <div
            className={`h-full ${allDone ? "bg-white" : "bg-slate-900"}`}
            style={{ width: `${take.lines.length ? (counted / take.lines.length) * 100 : 0}%` }}
          />
        </div>
        {allDone && (
          <p role="status" className="mt-3 rounded-lg bg-white px-3 py-2 text-sm font-medium text-green-900">
            All counted. Your stock doesn't change until you review and approve this on your computer.
          </p>
        )}
      </header>

      <div className="flex-1 overflow-y-auto overscroll-contain pb-24">
        {groups.map((group) => (
          <section key={group.key} aria-label={groupLabel(group)}>
            <h2 className="sticky top-0 flex justify-between gap-3 border-b border-slate-200 bg-slate-100 px-4 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <span>{groupLabel(group)}</span>
              <span className="flex-none tabular-nums">
                {countedInGroup(group, values)}/{group.lines.length}
              </span>
            </h2>
            <ul>
              {group.lines.map((line) => {
                const state = states[line.id];
                const error = typeof state === "object" ? state.error : null;
                return (
                  <li key={line.id} className="border-b border-slate-100 px-4 py-3">
                    <label className="flex items-center gap-3">
                      <span className="min-w-0 flex-1">
                        <span className="block text-[15px] leading-snug">{line.name}</span>
                        <span className="mt-0.5 block text-[13px] text-slate-500">
                          {line.location_label ? `${line.location_label} · ` : ""}
                          Expected {roundQty(line.expected_qty, line.unit)} {line.unit}
                          {Number(line.allocated_qty_at_start ?? 0) > 0 &&
                            ` · ${roundQty(line.allocated_qty_at_start, line.unit)} picked for orders`}
                        </span>
                      </span>
                      {/* Fixed width, so the name doesn't reflow when a figure appears. */}
                      <span className="w-11 flex-none text-right">
                        <Difference counted={values[line.id]} expected={line.expected_qty} />
                      </span>
                      {/* text-lg keeps iPhone Safari from zooming in when the box is tapped. */}
                      <input
                        data-count-box
                        type="number"
                        inputMode={wholeNumberStepFor(line.unit) === "1" ? "numeric" : "decimal"}
                        step={wholeNumberStepFor(line.unit)}
                        min="0"
                        enterKeyHint="next"
                        aria-label={`Counted: ${line.name}`}
                        value={values[line.id]}
                        placeholder="–"
                        onChange={(e) => type(line.id, e.target.value)}
                        onBlur={() => drafts[line.id] !== undefined && save(line.id)}
                        onKeyDown={nextBox}
                        className={`h-12 w-24 flex-none rounded-lg border px-3 text-right text-lg tabular-nums ${
                          error
                            ? "border-red-500"
                            : values[line.id] === ""
                              ? "border-slate-300"
                              : Number(values[line.id]) === Number(line.expected_qty)
                                ? "border-2 border-green-600 bg-green-50"
                                : "border-2 border-amber-500 bg-amber-50"
                        }`}
                      />
                    </label>
                    {error && (
                      <button type="button" onClick={() => save(line.id)} className="mt-1 text-left text-[13px] text-red-700">
                        Not saved: {error} <span className="font-semibold underline">Try again</span>
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
        <p className="px-4 py-6 text-center text-sm text-slate-500">
          Counts save as you type. When you've finished, review and approve on your computer.
        </p>
      </div>
    </div>
  );
}
