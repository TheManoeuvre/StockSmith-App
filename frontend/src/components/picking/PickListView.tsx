import { useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import type { PickLine } from "../../api/pickRuns";
import { alreadyText, lineKind, lineQty, orderShares, pickGroups, pickProgress } from "../../lib/pickList";
import { ConfirmDialog } from "../common/ConfirmDialog";
import { ErrorBanner } from "../common/ErrorBanner";
import { HelpLink } from "../help/HelpLink";
import { PrintSheet, type PaperSize } from "./PrintSheet";
import { ShortPick } from "./ShortPick";
import { usePickRun } from "./usePickRun";

const PAPER_KEY = "stocksmith-pick-paper";

/**
 * A pick list, on the computer (a table, with print) or on a phone or tablet (large rows to tap).
 * A tick moves that stock into Awaiting Orders.
 */
export function PickListView({ id, touch }: { id: number; touch: boolean }) {
  const { run, error, busy, pending, problems, toggle, short, pickAll, finish } = usePickRun(id);
  const navigate = useNavigate();
  const [confirming, setConfirming] = useState(false);
  const [paper, setPaper] = useState<PaperSize>(() =>
    localStorage.getItem(PAPER_KEY) === "Letter" ? "Letter" : "A4",
  );

  if (!run) {
    return error ? <ErrorBanner error={error} /> : <p className="p-4 text-sm text-slate-500">Loading…</p>;
  }
  const open = run.finished_at == null;
  const { done, total } = pickProgress(run);
  const outstanding = total - done;
  const already = run.lines.filter((l) => l.state === "already");
  const leave = () => void navigate({ to: touch ? "/" : "/orders" });
  const onFinish = () => (outstanding > 0 ? setConfirming(true) : finish(leave));

  const row = (line: PickLine) => {
    const picked = line.state === "picked";
    const missing = line.state === "not_found";
    const nothing = Number(line.qty) === 0;
    return (
      <li
        key={line.id}
        className={`rounded-xl border ${picked ? "border-green-200 bg-green-50" : missing ? "border-red-200 bg-red-50" : "border-slate-200 bg-white"}`}
      >
        <label className={`flex cursor-pointer items-center gap-3 px-3 ${touch ? "min-h-16 py-3" : "py-2"}`}>
          <input
            type="checkbox"
            checked={pending === line.id ? !picked : picked}
            disabled={!open || busy || missing}
            onChange={() => toggle(line)}
            className={touch ? "h-7 w-7 flex-none" : "h-4 w-4 flex-none"}
          />
          <span className="min-w-0 flex-1">
            <span className={`block font-semibold ${touch ? "text-[15px]" : "text-[13px]"}`}>{line.name}</span>
            <span className="block text-xs text-slate-600">
              {lineKind(line)}
              {line.orders.length > 0 && ` · ${orderShares(line)}`}
            </span>
          </span>
          <span className={`font-extrabold tabular-nums ${touch ? "text-2xl" : "text-lg"}`}>×{lineQty(line)}</span>
        </label>
        {(missing || (open && line.state === "to_pick") || (open && picked)) && (
          <div className="flex items-center justify-end gap-3 px-3 pb-1.5">
            {missing && (
              <span className="mr-auto text-xs font-semibold text-red-700">
                {nothing ? "None found here" : "Not found"}
              </span>
            )}
            {open && line.state === "to_pick" && (
              <ShortPick line={line} busy={busy} large={touch} onConfirm={(found) => short(line, found)} />
            )}
            {open && missing && (
              <button type="button" disabled={busy} onClick={() => toggle(line)} className="text-xs text-blue-700">
                Undo
              </button>
            )}
          </div>
        )}
      </li>
    );
  };

  const button = `rounded-md border border-slate-300 bg-white px-3 text-sm ${touch ? "min-h-11" : "py-1.5"}`;

  return (
    <div className={touch ? "h-dvh overflow-y-auto bg-slate-50 px-3 pb-16 pt-4 text-slate-900" : ""}>
      <div className="mx-auto flex max-w-3xl flex-col gap-3">
        <header className="flex flex-wrap items-center gap-2">
          <div className="mr-auto">
            <Link to={touch ? "/" : "/orders"} className="text-sm text-slate-500">
              ‹ {touch ? "Home" : "Orders"}
            </Link>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold">Pick list #{run.id}</h1>
              {!touch && <HelpLink doc="picking" />}
            </div>
            <p className="text-xs text-slate-600">
              Orders {run.order_refs.map((r) => `#${r}`).join(", ")}
              {!open && " · finished"}
            </p>
          </div>
          {!touch && (
            <>
              <select
                value={paper}
                onChange={(e) => {
                  const next = e.target.value as PaperSize;
                  localStorage.setItem(PAPER_KEY, next);
                  setPaper(next);
                }}
                aria-label="Paper size"
                className={button}
              >
                <option value="A4">A4</option>
                <option value="Letter">Letter</option>
              </select>
              <button type="button" onClick={() => window.print()} className={button}>
                Print
              </button>
              {open && outstanding > 0 && (
                <button type="button" disabled={busy} onClick={pickAll} className={button}>
                  Mark all picked
                </button>
              )}
            </>
          )}
          {open && (
            <button
              type="button"
              disabled={busy}
              onClick={onFinish}
              className={`rounded-md bg-slate-900 px-3 text-sm text-white ${touch ? "min-h-11" : "py-1.5"}`}
            >
              Finish
            </button>
          )}
        </header>

        <div className="flex items-center gap-2 text-xs text-slate-600">
          <progress value={done} max={total || 1} className="h-1.5 flex-1" aria-label="Lines picked" />
          {done} of {total} moved to Awaiting Orders
        </div>
        <ErrorBanner error={error} />
        {problems.map((p) => (
          <ErrorBanner key={p} error={p} />
        ))}
        {already.length > 0 && (
          <div className="rounded-lg border border-dashed border-slate-400 bg-white p-3 text-[13px]">
            <p className="font-semibold">Already in Awaiting Orders</p>
            {already.map((l) => (
              <p key={l.id}>{alreadyText(l)}</p>
            ))}
          </div>
        )}
        {total === 0 && <p className="text-sm text-slate-600">Nothing to walk for: it’s all set aside already.</p>}
        {pickGroups(run).map((group) => (
          <section key={group.title}>
            <h2 className="mb-1.5 text-[13px] font-semibold text-slate-700">{group.title}</h2>
            <ul className="flex flex-col gap-1.5">{group.lines.map(row)}</ul>
          </section>
        ))}
      </div>
      {!touch && <PrintSheet run={run} paper={paper} />}
      <ConfirmDialog
        open={confirming}
        title="Finish with items not picked?"
        body={`${outstanding} line${outstanding === 1 ? " is" : "s are"} not ticked. Those orders can be put on a new list.`}
        confirmLabel="Finish"
        tone="default"
        busy={busy}
        onConfirm={() => {
          setConfirming(false);
          finish(leave);
        }}
        onCancel={() => setConfirming(false)}
      />
    </div>
  );
}
