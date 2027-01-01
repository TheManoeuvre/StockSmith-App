import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { PackOrder } from "../../api/packing";
import { formatDayMonth } from "../../lib/format";
import { separateFiles } from "../../lib/personalization";
import { PLATFORM_LABELS } from "../../lib/platforms";

export type PackPrintMode = "pages" | "compact";
export interface PackPrintJob {
  orders: PackOrder[];
  mode: PackPrintMode;
}

const IMAGE_WAIT_MS = 5000;
const NEW_JOB = "stocksmith-pack-print";

const channel = (order: PackOrder) => (order.platform ? PLATFORM_LABELS[order.platform] : "Manual");
const due = (order: PackOrder) => (order.due ? `ship by ${formatDayMonth(order.due)}` : "no ship-by date");

function Qty({ qty, big }: { qty: number; big?: boolean }) {
  // Inverted above one, so it still reads on a black-and-white printer.
  return (
    <span
      className={`inline-block flex-none rounded px-2 text-center font-extrabold ${big ? "text-2xl" : "min-w-9 text-sm"} ${qty > 1 ? "bg-black text-white" : ""}`}
    >
      ×{qty}
    </span>
  );
}

const Box = () => <span className="inline-block h-3.5 w-3.5 flex-none rounded-sm border border-black" />;

function Personalisation({ text }: { text: string }) {
  const { text: words, files } = separateFiles(text);
  return (
    <>
      {words && <span className="font-bold">“{words}”</span>}
      {files.map((url) => (
        // Loaded from the marketplace's link and never stored; a file that isn't a picture is left out.
        <img
          key={url}
          src={url}
          alt=""
          referrerPolicy="no-referrer"
          onError={(e) => (e.currentTarget.style.display = "none")}
          className="mr-1 mt-1 inline-block h-24 w-24 object-cover"
        />
      ))}
    </>
  );
}

function Page({ order }: { order: PackOrder }) {
  return (
    <section className="page">
      <header className="flex items-start justify-between gap-4">
        <div>
          <div className="text-5xl font-extrabold">#{order.ref}</div>
          <div className="mt-1 text-sm">
            {channel(order)} · {due(order)}
            {order.shipping_profile_name && ` · ${order.shipping_profile_name}`}
          </div>
        </div>
        {order.box && (
          <div className="border-4 border-black px-4 py-2 text-right">
            <div className="text-xs">Box</div>
            <div className="text-xl font-bold">{order.box}</div>
          </div>
        )}
      </header>
      {order.lines.map((line) => (
        <div key={line.id} className="row flex items-center gap-3 border-t border-black py-3">
          <Box />
          <div className="flex-1">
            <div className="text-lg font-semibold">{line.name}</div>
            {line.sku && <div className="text-xs">SKU {line.sku}</div>}
            {line.personalisation && (
              <div className="text-base">
                <Personalisation text={line.personalisation} />
              </div>
            )}
          </div>
          <Qty qty={line.qty} big />
        </div>
      ))}
    </section>
  );
}

function Compact({ orders }: { orders: PackOrder[] }) {
  return (
    <>
      <header className="flex items-baseline justify-between pb-2">
        <h1 className="text-2xl font-bold">
          Pack list · {orders.length} order{orders.length === 1 ? "" : "s"}
        </h1>
        <span className="text-xs">{formatDayMonth(new Date().toISOString())}</span>
      </header>
      {orders.map((order) => (
        <section key={order.order_id} className="row border-t-2 border-black py-1.5">
          <div className="flex items-baseline gap-3">
            <strong className="text-lg">#{order.ref}</strong>
            <span className="text-xs">
              {channel(order)} · {due(order)}
            </span>
            <span className="flex-1 text-right text-sm font-bold">{order.box}</span>
            <span className="flex items-center gap-1 text-xs">
              Packed {order.packed ? <span className="font-bold">✓</span> : <Box />}
            </span>
          </div>
          {order.lines.map((line) => (
            <div key={line.id} className="flex items-center gap-2 py-0.5 text-sm">
              <Box />
              <Qty qty={line.qty} />
              <span className="flex-1">
                {line.name}
                {line.personalisation && (
                  <>
                    {" · "}
                    <Personalisation text={line.personalisation} />
                  </>
                )}
              </span>
              <span className="text-xs">{line.sku}</span>
            </div>
          ))}
        </section>
      ))}
      <p className="mt-3 text-xs">Bench sheet. Not for the parcel.</p>
    </>
  );
}

/** The paper pack list: rendered into <body>, hidden on screen, printed once its pictures load. */
function PackSheet({ job, onDone }: { job: PackPrintJob; onDone: () => void }) {
  const sheet = useRef<HTMLDivElement>(null);
  const paper = localStorage.getItem("stocksmith-pick-paper") === "Letter" ? "Letter" : "A4";

  useEffect(() => {
    let cancelled = false;
    const pictures = [...(sheet.current?.querySelectorAll("img") ?? [])].filter((i) => !i.complete);
    const loaded = Promise.all(
      pictures.map((i) => new Promise((done) => ["load", "error"].forEach((e) => i.addEventListener(e, done)))),
    );
    const timeout = new Promise((done) => setTimeout(done, IMAGE_WAIT_MS));
    void Promise.race([loaded, timeout]).then(() => {
      if (!cancelled) window.print();
    });
    window.addEventListener("afterprint", onDone);
    return () => {
      cancelled = true;
      window.removeEventListener("afterprint", onDone);
    };
  }, [job, onDone]);

  return createPortal(
    <div ref={sheet} className="pack-list-print" aria-hidden="true">
      <style>{`
        .pack-list-print { display: none; }
        @media print {
          @page { size: ${paper}; margin: 14mm; }
          html, body { margin: 0 !important; padding: 0 !important; background: #fff !important; }
          body > *:not(.pack-list-print) { display: none !important; }
          .pack-list-print { display: block; color: #000; print-color-adjust: exact; -webkit-print-color-adjust: exact; }
          .pack-list-print .row { break-inside: avoid; }
          .pack-list-print .page + .page { break-before: page; }
        }
      `}</style>
      {job.mode === "pages" ? (
        job.orders.map((order) => <Page key={order.order_id} order={order} />)
      ) : (
        <Compact orders={job.orders} />
      )}
    </div>,
    document.body,
  );
}

/** `print(job)` prints it; render `sheet` somewhere on the page that asked. */
export function usePackPrint() {
  const [job, setJob] = useState<PackPrintJob | null>(null);
  const [done] = useState(() => () => setJob(null));
  // The orders list stays mounted under an order's panel, and not every webview says when printing
  // ends: a new job drops any earlier sheet so only one thing ever prints.
  useEffect(() => {
    window.addEventListener(NEW_JOB, done);
    return () => window.removeEventListener(NEW_JOB, done);
  }, [done]);
  const print = useCallback((next: PackPrintJob) => {
    window.dispatchEvent(new Event(NEW_JOB));
    setJob(next);
  }, []);
  return { print, sheet: job ? <PackSheet job={job} onDone={done} /> : null };
}
