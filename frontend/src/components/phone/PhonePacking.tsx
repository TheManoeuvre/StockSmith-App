import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { packingApi } from "../../api/packing";
import { formatDayMonth } from "../../lib/format";
import { separateFiles } from "../../lib/personalization";
import { PLATFORM_LABELS } from "../../lib/platforms";
import { ErrorBanner } from "../common/ErrorBanner";
import { PackLines } from "../packing/PackLines";
import { usePacking } from "../packing/usePacking";

/** Shared by the home screen card and the packing screen. */
export function usePackQueue() {
  const query = useQuery({
    queryKey: ["orders", "pack-list", "ready"],
    queryFn: () => packingApi.list(null),
    refetchInterval: 15000,
  });
  return { ...query, waiting: query.data?.orders.filter((o) => !o.packed) };
}

export function PackingCard() {
  const { waiting } = usePackQueue();
  return (
    <Link to="/pack" className="mb-3 block rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <span className="block font-semibold">Packing</span>
      {waiting && (
        <span className="mt-1 block text-sm text-slate-500">
          {waiting.length === 0 ? "Nothing waiting to be packed" : `${waiting.length} to pack`}
        </span>
      )}
      <span className="mt-2 block text-sm font-semibold text-blue-700">View ›</span>
    </Link>
  );
}

/** One order at a time, soonest due first. */
export function PhonePacking() {
  const { waiting, error } = usePackQueue();
  const { pack, error: packError, problems } = usePacking();
  const [skip, setSkip] = useState(0);
  const order = waiting?.[skip % (waiting.length || 1)];

  return (
    <div className="h-dvh overflow-y-auto bg-slate-50 px-3 pb-16 pt-4 text-slate-900">
      <div className="mx-auto flex max-w-3xl flex-col gap-3">
        <header className="flex items-center gap-2">
          <div className="mr-auto">
            <Link to="/" className="text-sm text-slate-500">
              ‹ Home
            </Link>
            <h1 className="text-xl font-semibold">{order ? `Pack #${order.ref}` : "Packing"}</h1>
            {order && (
              <p className="text-xs text-slate-600">
                {order.platform ? PLATFORM_LABELS[order.platform] : "Manual"}
                {order.due && ` · ship by ${formatDayMonth(order.due)}`}
                {` · ${waiting!.length} to pack`}
              </p>
            )}
          </div>
          {order && (
            <button
              type="button"
              disabled={pack.isPending}
              onClick={() => pack.mutate({ ids: [order.order_id], packed: true })}
              className="min-h-11 rounded-md bg-slate-900 px-3 text-sm text-white"
            >
              Mark packed
            </button>
          )}
        </header>
        <ErrorBanner error={error ?? packError} />
        {problems.map((p) => (
          <ErrorBanner key={p} error={p} />
        ))}
        {!waiting && !error && <p className="text-sm text-slate-500">Loading…</p>}
        {waiting && !order && (
          <p className="text-sm text-slate-600">
            Nothing waiting to be packed. Orders appear here once fully allocated. An order that needs a box check is
            confirmed on your computer first.
          </p>
        )}
        {order && (
          <>
            {order.box && (
              <div className="rounded-xl border border-slate-200 bg-white p-3">
                <div className="text-xs text-slate-600">Use this box</div>
                <div className="text-lg font-bold">{order.box}</div>
              </div>
            )}
            <PackLines
              key={order.order_id}
              lines={order.lines}
              touch
              personalisation={(text) => {
                const { text: words, files } = separateFiles(text);
                return [words, files.length > 0 && `${files.length} file(s): see your computer`]
                  .filter(Boolean)
                  .join(" · ");
              }}
            />
            {waiting!.length > 1 && (
              <button
                type="button"
                onClick={() => setSkip((n) => n + 1)}
                className="min-h-11 rounded-md border border-slate-300 bg-white px-3 text-sm"
              >
                Skip to next order
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
