import { Link, Navigate, Outlet, useRouterState } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { stockTakesApi } from "../../api/stockTakes";
import type { StockTake } from "../../api/types";
import appIcon from "../../assets/app-icon.png";
import { formatDayMonth } from "../../lib/format";
import { DevEditionBanner } from "../common/DevEditionBanner";
import { ErrorBanner } from "../common/ErrorBanner";
import { StockTakeIcon } from "../common/NavIcons";
import { SampleWorkspaceBanner } from "../onboarding/SampleWorkspace";

/**
 * What a phone gets instead of the sidebar app: a home screen, and only the screens designed for
 * a phone. Any other address goes home. Add a section to PhoneHome as each new screen is built.
 */
export function PhoneShell() {
  const path = useRouterState({ select: (s) => s.location.pathname });
  if (/^\/stock-takes\/\d+$/.test(path)) return <Outlet />;
  if (path !== "/") return <Navigate to="/" replace />;
  return <PhoneHome />;
}

function PhoneHome() {
  const { data: takes, error } = useQuery({
    queryKey: ["stock-takes"],
    queryFn: stockTakesApi.list,
    refetchInterval: 5000,
  });
  const open = takes?.filter((t) => t.status === "open") ?? [];

  return (
    <div className="flex h-dvh flex-col bg-slate-50 text-slate-900">
      {__DEV_EDITION__ && <DevEditionBanner />}
      <SampleWorkspaceBanner />
      <main className="flex-1 overflow-y-auto px-4 pb-24 pt-6">
        <div className="mb-6 flex items-center gap-2">
          <img src={appIcon} alt="" className="h-8 w-8" />
          <h1 className="text-xl font-semibold">StockSmith</h1>
        </div>
        <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-600">
          <StockTakeIcon /> Stock take
        </h2>
        {error && <ErrorBanner error={error} />}
        {!takes && !error && <p className="text-slate-500">Loading…</p>}
        {takes && open.length === 0 && (
          <p className="rounded-xl border border-dashed border-slate-300 p-4 text-slate-600">
            Nothing to count. Start a stock take on your computer and it appears here.
          </p>
        )}
        <ul className="flex flex-col gap-3">
          {open.map((take) => (
            <li key={take.id}>
              <TakeCard take={take} />
            </li>
          ))}
        </ul>
      </main>
    </div>
  );
}

function TakeCard({ take }: { take: StockTake }) {
  const done = take.line_count > 0 && take.completed_count === take.line_count;
  return (
    <Link
      to="/stock-takes/$stockTakeId"
      params={{ stockTakeId: String(take.id) }}
      className={`block rounded-xl border p-4 shadow-sm ${done ? "border-green-600 bg-green-50" : "border-slate-200 bg-white"}`}
    >
      <span className="flex items-baseline justify-between gap-3">
        <span className="font-semibold">Stock take #{take.id}</span>
        <span className="text-sm tabular-nums text-slate-500">
          {take.completed_count} of {take.line_count}
        </span>
      </span>
      <span className="mt-1 block text-sm text-slate-500">
        {take.scope_description} · started {formatDayMonth(take.started_at)}
      </span>
      <span className={`mt-2 block text-sm font-medium ${done ? "text-green-800" : "text-blue-700"}`}>
        {done ? "All counted. Approve on your computer." : "Count ›"}
      </span>
    </Link>
  );
}
