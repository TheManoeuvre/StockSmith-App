import { useState } from "react";
import { Link, Navigate, Outlet, useRouterState } from "@tanstack/react-router";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { purchasesApi } from "../../api/purchases";
import { stockTakesApi } from "../../api/stockTakes";
import type { CountSuggestion, StockTake } from "../../api/types";
import appIcon from "../../assets/app-icon.png";
import { useDevice } from "../../hooks/useDevice";
import { useReorderList } from "../../hooks/useReorderList";
import { formatDayMonth } from "../../lib/format";
import { DevEditionBanner } from "../common/DevEditionBanner";
import { ErrorBanner } from "../common/ErrorBanner";
import { PhonePicking } from "../picking/PhonePicking";
import { SampleWorkspaceBanner } from "../onboarding/SampleWorkspace";
import { PhoneMaterialDetail, PhoneMaterials, START_FILTERS } from "./PhoneMaterials";
import { isOpen, isOverdue, PhonePurchaseDetail, PhonePurchases } from "./PhonePurchases";
import { PackingCard, PhonePacking } from "./PhonePacking";
import { CopyConnectionLink } from "./CopyConnectionLink";
import { MAX_SIZE, SuggestionCard } from "./SuggestionCard";

const SIZE_KEY = "stocksmith-suggestion-size";
const DEFAULT_SIZE = 10;

function savedSize(): number {
  const n = Number(localStorage.getItem(SIZE_KEY));
  return Number.isInteger(n) && n >= 1 && n <= MAX_SIZE ? n : DEFAULT_SIZE;
}

/**
 * What a phone or tablet gets instead of the sidebar app: a home screen, and only the screens
 * designed for touch. Any other address goes home. Add a section to PhoneHome as each new screen
 * is built.
 */
export function PhoneShell() {
  const path = useRouterState({ select: (s) => s.location.pathname });
  // Held here so the list is as you left it when you come back from a material.
  const [filters, setFilters] = useState(START_FILTERS);
  if (/^\/(stock-takes|pick-lists)\/\d+$/.test(path)) return <Outlet />;
  if (path === "/materials") return <PhoneMaterials filters={filters} onFilters={setFilters} />;
  const material = /^\/materials\/(\d+)$/.exec(path);
  if (material) return <PhoneMaterialDetail id={Number(material[1])} />;
  if (path === "/pack") return <PhonePacking />;
  if (path === "/purchases") return <PhonePurchases />;
  const purchase = /^\/purchases\/(\d+)$/.exec(path);
  if (purchase) return <PhonePurchaseDetail key={purchase[1]} id={Number(purchase[1])} />;
  if (path !== "/") return <Navigate to="/" replace />;
  return <PhoneHome />;
}

function PhoneHome() {
  const device = useDevice();
  const [size, setSize] = useState(savedSize);
  const [skip, setSkip] = useState(0);
  const { data: takes, error } = useQuery({
    queryKey: ["stock-takes"],
    queryFn: stockTakesApi.list,
    refetchInterval: 5000,
  });
  // Under "stock-takes" so that starting or counting one refreshes it too.
  const { data: suggestion, error: suggestionError } = useQuery({
    queryKey: ["stock-takes", "suggestion", size, skip],
    queryFn: () => stockTakesApi.suggestion(size, skip),
    placeholderData: keepPreviousData,
    refetchInterval: 30000,
  });
  const open = takes?.filter((t) => t.status === "open") ?? [];
  const tablet = device.kind === "tablet";
  // Takes waiting on the computer while more is due: worth a nudge, never a block.
  const nudge = suggestion && suggestion.stats.waiting_takes > 0 && suggestion.stats.still_due > 0;

  const changeSize = (next: number) => {
    localStorage.setItem(SIZE_KEY, String(next));
    setSize(next);
  };

  return (
    <div className="flex h-dvh flex-col bg-slate-50 text-slate-900">
      {__DEV_EDITION__ && <DevEditionBanner />}
      <SampleWorkspaceBanner />
      <main className={`flex-1 overflow-y-auto pb-24 pt-6 ${tablet ? "px-8" : "px-4"}`}>
        <div className="mb-5 flex items-center gap-2">
          <img src={appIcon} alt="" className="h-8 w-8" />
          <h1 className="text-xl font-semibold">StockSmith</h1>
        </div>
        {nudge && (
          <p role="alert" className="mb-5 rounded-xl border border-red-600 bg-red-50 px-4 py-3 text-sm text-red-800">
            <strong>
              ⚑ {suggestion.stats.waiting_takes} stock take{suggestion.stats.waiting_takes === 1 ? " is" : "s are"} waiting
              for your approval
            </strong>{" "}
            and {suggestion.stats.still_due} item{suggestion.stats.still_due === 1 ? " is" : "s are"} still due. Approve on
            your computer.
          </p>
        )}
        {error && <ErrorBanner error={error} />}
        {!takes && !error && <p className="text-slate-500">Loading…</p>}
        <PackingCard />
        <MaterialsCard />
        <PurchasesCard />
        <div
          className={
            !tablet
              ? "flex flex-col gap-6"
              : device.wide
                ? "grid grid-cols-[1fr_1.15fr_0.85fr] items-start gap-5"
                : "grid grid-cols-2 items-start gap-4"
          }
        >
          <Section title="Picking" className={tablet && !device.wide ? "col-span-2" : ""}>
            <PhonePicking />
          </Section>
          {open.length > 0 && (
            <Section title="Stock takes" className={tablet && !device.wide ? "col-span-2" : ""}>
              <ul className={tablet && !device.wide ? "grid grid-cols-2 gap-3" : "flex flex-col gap-3"}>
                {open.map((take) => (
                  <li key={take.id}>
                    <TakeCard take={take} flagged={!!nudge} />
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {takes && (
            <Section title={open.length > 0 ? "Suggested next" : "Suggested stock take"}>
              <ErrorBanner error={suggestionError} />
              {suggestion && (
                <SuggestionCard
                  suggestion={suggestion}
                  size={size}
                  onSize={changeSize}
                  onSkip={() => setSkip((n) => n + 1)}
                />
              )}
            </Section>
          )}
          {tablet && suggestion && (
            <Section title="Where you stand">
              <Stats stats={suggestion.stats} />
            </Section>
          )}
        </div>
        <CopyConnectionLink />
      </main>
    </div>
  );
}

function PurchasesCard() {
  const { data } = useQuery({ queryKey: ["purchases"], queryFn: () => purchasesApi.list() });
  const open = data?.filter(isOpen);
  const overdue = open?.filter(isOverdue).length ?? 0;
  return (
    <Link to="/purchases" className="mb-6 block rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <span className="block font-semibold">Purchases</span>
      {open && (
        <span className="mt-1 block text-sm text-slate-500">
          {open.length === 0 ? "Nothing on order" : `${open.length} open`}
          {overdue > 0 && ` · ${overdue} overdue`}
        </span>
      )}
      <span className="mt-2 block text-sm font-semibold text-blue-700">View ›</span>
    </Link>
  );
}

function MaterialsCard() {
  const { toReorder } = useReorderList();
  return (
    <Link to="/materials" className="mb-3 block rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <span className="block font-semibold">Materials</span>
      {toReorder != null && (
        <span className="mt-1 block text-sm text-slate-500">
          {toReorder === 0 ? "Nothing to reorder" : `${toReorder} to reorder`}
        </span>
      )}
      <span className="mt-2 block text-sm font-semibold text-blue-700">View ›</span>
    </Link>
  );
}

function Section({ title, className = "", children }: { title: string; className?: string; children: React.ReactNode }) {
  return (
    <section className={`min-w-0 ${className}`}>
      <h2 className="mb-2 text-[13px] font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
      {children}
    </section>
  );
}

function Stats({ stats }: { stats: CountSuggestion["stats"] }) {
  const rows: [string, number][] = [
    ["Items due", stats.due],
    ["Never counted", stats.never_counted],
    ["Counted this week", stats.counted_this_week],
    ["Waiting for approval", stats.awaiting_approval],
  ];
  return (
    <dl className="rounded-xl border border-slate-200 bg-white px-4 py-1">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between border-b border-slate-100 py-2.5 text-sm last:border-0">
          <dt>{label}</dt>
          <dd className="text-base font-semibold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function TakeCard({ take, flagged }: { take: StockTake; flagged: boolean }) {
  const done = take.line_count > 0 && take.completed_count === take.line_count;
  const differences = take.difference_count;
  return (
    <Link
      to="/stock-takes/$stockTakeId"
      params={{ stockTakeId: String(take.id) }}
      className={`block rounded-xl border p-4 shadow-sm ${
        !done ? "border-slate-200 bg-white" : flagged ? "border-red-600 bg-white" : "border-green-600 bg-green-50"
      }`}
    >
      <span className="flex items-baseline justify-between gap-3">
        <span className="font-semibold">Stock take #{take.id}</span>
        <span className="text-sm tabular-nums text-slate-500">
          {take.completed_count} of {take.line_count}
        </span>
      </span>
      <span className="mt-1 block text-sm text-slate-500">
        {take.scope_description} · started {formatDayMonth(take.started_at)}
        {done && ` · ${differences === 0 ? "all match" : `${differences} difference${differences === 1 ? "" : "s"}`}`}
      </span>
      <span
        className={`mt-2 block text-sm font-semibold ${!done ? "text-blue-700" : flagged ? "text-red-700" : "text-green-800"}`}
      >
        {!done ? "Count ›" : flagged ? "⚑ Waiting for approval" : "All counted. Approve on your computer."}
      </span>
    </Link>
  );
}
