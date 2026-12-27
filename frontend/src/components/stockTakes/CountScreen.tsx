import { Link } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { stockTakesApi } from "../../api/stockTakes";
import type { StockTakeDetail, StockTakeLine } from "../../api/types";
import type { Device } from "../../hooks/useDevice";
import { displayQty, roundQty, wholeNumberStepFor } from "../../lib/format";
import { countedInGroup, groupLabel, groupLines } from "./groupLines";
import { ItemPanel } from "./ItemPanel";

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

type Filter = "all" | "todo" | "diff";
const FILTERS: [Filter, string][] = [
  ["all", "All"],
  ["todo", "Not counted"],
  ["diff", "Differences"],
];

function fits(filter: Filter, value: string, line: StockTakeLine): boolean {
  if (filter === "todo") return value === "";
  if (filter === "diff") return value !== "" && Number(value) !== Number(line.expected_qty);
  return true;
}

function asTyped(line: StockTakeLine): string {
  return line.counted_qty === null ? "" : roundQty(line.counted_qty, line.unit);
}

/**
 * Counting while walking the shelves: one scrolling list, the expected figure, and a box to
 * type in. Each count saves on its own, because a phone can lock or drop the page at any
 * moment. Starting, approving and abandoning a take stay on the computer.
 */
export function CountScreen({ take, device }: { take: StockTakeDetail; device: Device }) {
  const { wide } = device;
  const tablet = device.kind === "tablet";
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

  const values: Record<number, string> = Object.fromEntries(
    take.lines.map((l) => [l.id, drafts[l.id] ?? asTyped(l)]),
  );
  // Which lines a filter shows is decided when it is chosen (plus any that come to fit), so a row
  // never disappears from under your finger while you're typing in it.
  const [filter, setFilter] = useState<Filter>("all");
  const [kept, setKept] = useState<Set<number>>(new Set());
  const chooseFilter = (next: Filter) => {
    setKept(new Set(take.lines.filter((l) => fits(next, values[l.id], l)).map((l) => l.id)));
    setFilter(next);
  };
  const visible = take.lines.filter((l) => filter === "all" || kept.has(l.id) || fits(filter, values[l.id], l));
  const groups = groupLines(visible);
  const allGroups = useMemo(() => groupLines(take.lines), [take.lines]);

  const [selectedId, setSelectedId] = useState<number | null>(null);
  // The first key after picking a line replaces what is there, as selecting the text would.
  const fresh = useRef(true);
  const selected =
    visible.find((l) => l.id === selectedId) ?? visible.find((l) => values[l.id] === "") ?? visible[0];
  const select = (lineId: number) => {
    if (lineId !== selected?.id) fresh.current = true;
    setSelectedId(lineId);
  };
  const { data: info } = useQuery({
    queryKey: ["stock-takes", take.id, "item-info"],
    queryFn: () => stockTakesApi.itemInfo(take.id),
    enabled: wide,
  });

  const goTo = (lineId: number) => {
    fresh.current = true;
    setSelectedId(lineId);
    const box = document.getElementById(`count-${lineId}`);
    box?.focus({ preventScroll: true });
    box?.scrollIntoView?.({ block: "nearest" });
  };
  const next = (fromId: number) => {
    save(fromId);
    const following = visible[visible.findIndex((l) => l.id === fromId) + 1];
    if (following) goTo(following.id);
    else document.getElementById(`count-${fromId}`)?.blur();
  };
  const nextOnEnter = (lineId: number) => (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") next(lineId);
  };
  const press = (key: string) => {
    if (!selected) return;
    const before = fresh.current ? "" : values[selected.id];
    let value: string;
    if (key === "⌫") value = before === "" && fresh.current ? "" : before.slice(0, -1);
    else if (key === ".") value = before.includes(".") ? before : `${before || "0"}.`;
    else value = before === "0" ? key : before + key;
    fresh.current = false;
    setSelectedId(selected.id);
    type(selected.id, value);
  };
  const matchExpected = () => {
    if (!selected) return;
    setSelectedId(selected.id);
    fresh.current = true;
    type(selected.id, roundQty(selected.expected_qty, selected.unit));
    save(selected.id);
  };

  // Tablets list the groups down the side, marking the one in view.
  const list = useRef<HTMLDivElement>(null);
  const [atGroup, setAtGroup] = useState<string | null>(null);
  const sectionOf = (key: string) =>
    [...(list.current?.querySelectorAll<HTMLElement>("[data-group]") ?? [])].find((el) => el.dataset.group === key);
  const onScroll = () => {
    const sections = [...(list.current?.querySelectorAll<HTMLElement>("[data-group]") ?? [])];
    const top = list.current!.scrollTop + 8;
    setAtGroup(sections.filter((el) => el.offsetTop <= top).pop()?.dataset.group ?? null);
  };
  const jumpTo = (key: string) => {
    const section = sectionOf(key);
    if (section && list.current) list.current.scrollTop = section.offsetTop;
    setAtGroup(key);
  };

  const counted = take.lines.filter((l) => values[l.id] !== "" && typeof states[l.id] !== "object").length;

  const unsaved = take.lines.filter((l) => typeof states[l.id] === "object").length;
  const saving = !unsaved && Object.keys(drafts).length > 0;
  const allDone = take.lines.length > 0 && counted === take.lines.length;

  return (
    <div role="dialog" aria-modal="true" aria-label={`Stock take #${take.id}`} className="fixed inset-0 z-40 flex flex-col bg-white">
      <header className={`flex-none border-b px-4 pb-3 pt-4 ${allDone ? "border-green-700 bg-green-600 text-white" : "border-slate-200"}`}>
        <div className={wide ? "flex items-center gap-5" : "contents"}>
        <div className={`flex items-center justify-between gap-3 ${wide ? "flex-none" : ""}`}>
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
        <div className={`h-1.5 overflow-hidden rounded-full ${wide ? "flex-1" : "mt-2"} ${allDone ? "bg-green-800" : "bg-slate-200"}`}>
          <div
            className={`h-full ${allDone ? "bg-white" : "bg-slate-900"}`}
            style={{ width: `${take.lines.length ? (counted / take.lines.length) * 100 : 0}%` }}
          />
        </div>
        <div role="group" aria-label="Show" className={`flex rounded-lg bg-slate-100 p-0.5 ${wide ? "flex-none" : "mt-3"}`}>
          {FILTERS.map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-pressed={filter === key}
              onClick={() => chooseFilter(key)}
              className={`flex-1 whitespace-nowrap rounded-md px-3 py-2 text-[13px] font-semibold ${
                filter === key ? "bg-white text-slate-900 shadow" : "text-slate-600"
              }`}
            >
              {label}{" "}
              <span className="font-medium text-slate-400">
                {take.lines.filter((l) => fits(key, values[l.id], l)).length}
              </span>
            </button>
          ))}
        </div>
        </div>
        {allDone && (
          <p role="status" className="mt-3 rounded-lg bg-white px-3 py-2 text-sm font-medium text-green-900">
            All counted. Your stock doesn't change until you review and approve this on your computer.
          </p>
        )}
      </header>

      <div className="flex min-h-0 flex-1">
      {tablet && (
        <nav aria-label="Categories" className="w-52 flex-none overflow-y-auto border-r border-slate-200 bg-slate-50 p-2">
          {allGroups.map((group, i) => {
            const done = countedInGroup(group, values) === group.lines.length;
            const here = (atGroup ?? groups[0]?.key) === group.key;
            return (
              <div key={group.key}>
                {group.section !== allGroups[i - 1]?.section && (
                  <p className="px-2.5 pb-1 pt-3 text-[11px] font-bold uppercase text-slate-400">{group.section}</p>
                )}
                <button
                  type="button"
                  aria-current={here ? "true" : undefined}
                  onClick={() => jumpTo(group.key)}
                  className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-3 text-left text-sm ${
                    here ? "bg-slate-900 text-white" : done ? "text-green-700" : ""
                  }`}
                >
                  <span>{groupLabel(group)}</span>
                  <span className={`flex-none text-[13px] tabular-nums ${here ? "text-slate-300" : done ? "" : "text-slate-500"}`}>
                    {done ? "✓" : `${countedInGroup(group, values)}/${group.lines.length}`}
                  </span>
                </button>
              </div>
            );
          })}
        </nav>
      )}
      <div ref={list} onScroll={tablet ? onScroll : undefined} className="relative flex-1 overflow-y-auto overscroll-contain pb-24">
        {groups.length === 0 && (
          <p className="px-4 py-8 text-center text-slate-500">
            {filter === "todo" ? "Everything is counted." : "No differences."}
          </p>
        )}
        {groups.map((group) => {
          const whole = allGroups.find((g) => g.key === group.key)!;
          return (
          <section key={group.key} data-group={group.key} aria-label={groupLabel(group)}>
            <h2 className="sticky top-0 flex justify-between gap-3 border-b border-slate-200 bg-slate-100 px-4 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <span>{groupLabel(group)}</span>
              <span className="flex-none tabular-nums">
                {countedInGroup(whole, values)}/{whole.lines.length}
              </span>
            </h2>
            <ul>
              {group.lines.map((line) => {
                const state = states[line.id];
                const error = typeof state === "object" ? state.error : null;
                return (
                  <li
                    key={line.id}
                    className={`border-b border-slate-100 px-4 py-3 ${
                      wide && line.id === selected?.id ? "bg-blue-50 shadow-[inset_4px_0_0_#2563eb]" : ""
                    }`}
                  >
                    <label className="flex items-center gap-3">
                      <span className="min-w-0 flex-1">
                        <span className="block text-[15px] leading-snug">{line.name}</span>
                        <span className="mt-0.5 block text-[13px] text-slate-500">
                          {/* Not repeated when the heading already names the place. */}
                          {line.location_label && line.location_label !== groupLabel(group) ? `${line.location_label} · ` : ""}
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
                        id={`count-${line.id}`}
                        // With the side pad the system keyboard stays away; a plain text box
                        // also keeps a half-typed "1." that a number box would blank.
                        type={wide ? "text" : "number"}
                        inputMode={wide ? "none" : wholeNumberStepFor(line.unit) === "1" ? "numeric" : "decimal"}
                        step={wide ? undefined : wholeNumberStepFor(line.unit)}
                        min={wide ? undefined : "0"}
                        onFocus={() => select(line.id)}
                        enterKeyHint="next"
                        aria-label={`Counted: ${line.name}`}
                        value={values[line.id]}
                        placeholder="–"
                        onChange={(e) => type(line.id, e.target.value)}
                        onBlur={() => drafts[line.id] !== undefined && save(line.id)}
                        onKeyDown={nextOnEnter(line.id)}
                        className={`flex-none rounded-lg border px-3 text-right tabular-nums ${
                          tablet ? "h-[54px] w-32 text-xl" : "h-12 w-24 text-lg"
                        } ${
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
          );
        })}
        <p className="px-4 py-6 text-center text-sm text-slate-500">
          Counts save as you type. When you've finished, review and approve on your computer.
        </p>
      </div>
      {wide && (
        <ItemPanel
          line={selected}
          info={info?.find((i) => i.line_id === selected?.id)}
          onKey={press}
          onMatch={matchExpected}
          onNext={() => selected && next(selected.id)}
        />
      )}
      </div>
    </div>
  );
}
