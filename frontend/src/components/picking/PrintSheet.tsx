import { createPortal } from "react-dom";
import type { PickRun } from "../../api/pickRuns";
import { alreadyText, lineKind, lineQty, orderShares, pickGroups } from "../../lib/pickList";

export type PaperSize = "A4" | "Letter";

/** The paper pick list: rendered into <body>, hidden on screen, and the only thing a print shows. */
export function PrintSheet({ run, paper }: { run: PickRun; paper: PaperSize }) {
  const groups = pickGroups(run)
    .map((g) => ({ ...g, lines: g.lines.filter((l) => Number(l.qty) > 0) }))
    .filter((g) => g.lines.length > 0);
  const already = run.lines.filter((l) => l.state === "already");
  const lines = groups.reduce((n, g) => n + g.lines.length, 0);

  return createPortal(
    <div className="pick-list-print" aria-hidden="true">
      <style>{`
        .pick-list-print { display: none; }
        @media print {
          @page { size: ${paper}; margin: 14mm; }
          html, body { margin: 0 !important; padding: 0 !important; background: #fff !important; }
          body > *:not(.pick-list-print) { display: none !important; }
          .pick-list-print { display: block; color: #000; }
          .pick-list-print h2 { break-after: avoid; }
          .pick-list-print .row { break-inside: avoid; }
        }
      `}</style>
      <header className="flex items-end justify-between">
        <h1 className="text-2xl font-bold">Pick list</h1>
        <div className="text-right text-xs">
          {new Date(run.created_at).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}
          <br />
          Orders {run.order_refs.map((r) => `#${r}`).join(", ")}
        </div>
      </header>
      {already.length > 0 && (
        <div className="row mt-4 border border-dashed border-black p-2 text-xs">
          <b>Already in Awaiting Orders</b>
          {already.map((l) => (
            <div key={l.id}>{alreadyText(l)}</div>
          ))}
        </div>
      )}
      {groups.map((group) => (
        <section key={group.title} className="mt-4">
          <h2 className="border-b-2 border-black pb-1 text-sm font-bold">{group.title}</h2>
          {group.lines.map((line) => (
            <div key={line.id} className="row flex items-center gap-3 border-b border-slate-400 py-2">
              <span className="flex h-5 w-5 flex-none items-center justify-center border border-black text-xs">
                {line.state === "picked" ? "✓" : ""}
              </span>
              <span className="flex-1">
                <span className="block text-sm font-semibold">{line.name}</span>
                <span className="block text-xs">
                  {lineKind(line)} · {orderShares(line)}
                </span>
              </span>
              <span
                className={`px-2 text-xl font-extrabold ${Number(line.qty) > 1 ? "rounded border-2 border-black" : ""}`}
              >
                ×{lineQty(line)}
              </span>
            </div>
          ))}
        </section>
      ))}
      <p className="mt-4 text-xs">
        {run.order_ids.length} orders · {lines} lines · take picked items to Awaiting Orders
      </p>
    </div>,
    document.body,
  );
}
