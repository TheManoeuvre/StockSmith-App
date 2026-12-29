import { Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { locationsApi } from "../../api/locations";
import { purchasesApi } from "../../api/purchases";
import { suppliersApi } from "../../api/suppliers";
import type { Material } from "../../api/types";
import { useMaterialCategories } from "../../hooks/useMaterialCategories";
import { useMaterialImageUrl } from "../../hooks/useMaterialImageUrl";
import { useReorderList, type ReorderItem } from "../../hooks/useReorderList";
import { formatDayMonth, isLowStock, roundQty, unitLabel } from "../../lib/format";
import { formatWeeksShort, STOCKOUT_BADGE_CLASS } from "../../lib/forecast";
import { pathLabel } from "../../lib/locations";
import { webUrl } from "../../lib/links";
import { LayersIcon } from "../products/ProductImage";
import { DevEditionBanner } from "../common/DevEditionBanner";
import { ErrorBanner } from "../common/ErrorBanner";
import { SampleWorkspaceBanner } from "../onboarding/SampleWorkspace";

export interface MaterialFilters {
  query: string;
  category: string;
  tab: "reorder" | "all";
}

export const START_FILTERS: MaterialFilters = { query: "", category: "", tab: "reorder" };

const GROUPS = [
  ["now", "Order now"],
  ["soon", "Order soon"],
  ["on-order", "Already on order"],
  [null, "Everything else"],
] as const;

export function PhoneMaterials({
  filters,
  onFilters,
}: {
  filters: MaterialFilters;
  onFilters: (f: MaterialFilters) => void;
}) {
  const { items, error, toReorder } = useReorderList();
  const { categories } = useMaterialCategories();
  const places = usePlaces();
  const arrivals = useArrivals();
  const needle = filters.query.trim().toLowerCase();

  const found = (items ?? []).filter(({ material: m }) => {
    if (filters.category && m.category !== filters.category) return false;
    return `${m.name} ${m.colour ?? ""} ${m.material_type_name ?? ""} ${m.barcode ?? ""}`
      .toLowerCase()
      .includes(needle);
  });
  const groups = GROUPS.filter(([group]) => group !== null || filters.tab === "all")
    .map(([group, title]) => ({
      title,
      rows: found.filter((i) => i.group === group).sort(byUrgency),
    }))
    .filter((g) => g.rows.length > 0);

  const control = "h-11 rounded-xl border border-slate-300 bg-white text-base";

  return (
    <Screen
      header={
        <>
          <Link to="/" className="flex h-11 items-center text-[15px] font-semibold text-blue-700">
            ‹ Home
          </Link>
          <h1 className="mb-3 text-xl font-semibold">Materials</h1>
          <div className="flex gap-2">
            <input
              type="search"
              aria-label="Search materials"
              placeholder="Search"
              className={`${control} min-w-0 flex-1 px-3`}
              value={filters.query}
              onChange={(e) => onFilters({ ...filters, query: e.target.value })}
            />
            <select
              aria-label="Category"
              className={`${control} w-40 shrink-0 px-2`}
              value={filters.category}
              onChange={(e) => onFilters({ ...filters, category: e.target.value })}
            >
              <option value="">All categories</option>
              {categories.map((c) => (
                <option key={c.id} value={c.name}>
                  {c.name.charAt(0).toUpperCase() + c.name.slice(1)}
                </option>
              ))}
            </select>
          </div>
          <div className="mt-3 flex gap-1 rounded-xl bg-slate-200 p-1">
            {(
              [
                ["reorder", "To reorder", toReorder],
                ["all", "All", items?.length],
              ] as const
            ).map(([tab, label, count]) => (
              <button
                key={tab}
                type="button"
                aria-pressed={filters.tab === tab}
                className={`h-11 flex-1 rounded-lg text-sm font-semibold ${filters.tab === tab ? "bg-white" : ""}`}
                onClick={() => onFilters({ ...filters, tab })}
              >
                {label}
                {count != null && ` (${count})`}
              </button>
            ))}
          </div>
        </>
      }
    >
      {error && <ErrorBanner error={error} />}
      {!items && !error && <p className="text-slate-500">Loading…</p>}
      {groups.map((g) => (
        <section key={g.title} className="mb-5">
          <h2 className="mb-2 text-[13px] font-semibold uppercase tracking-wide text-slate-500">{g.title}</h2>
          <ul className="flex flex-col gap-2">
            {g.rows.map(({ material: m, group }) => {
              const onOrder = Number(m.on_order_qty ?? 0) > 0;
              const due = arrivals.get(m.id);
              const place = places.get(m.id);
              return (
                <li key={m.id}>
                  <Link
                    to="/materials/$materialId"
                    params={{ materialId: String(m.id) }}
                    className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-3"
                  >
                    <Swatch material={m} className="h-10 w-10" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[15px] font-semibold break-words">{m.name}</span>
                      <span className="block text-[13px] text-slate-500">
                        {quantity(m, m.current_qty)} left{place && ` · ${place}`}
                      </span>
                      {onOrder && (
                        <span className="block text-[13px] font-medium text-blue-700">
                          {quantity(m, m.on_order_qty)} on order{due && `, due ${formatDayMonth(due)}`}
                        </span>
                      )}
                    </span>
                    <Cover material={m} flagged={group !== null} />
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      {items && groups.length === 0 && (
        <p className="py-6 text-center text-slate-500">
          {items.length === 0
            ? "No materials yet. Add them on your computer."
            : needle || filters.category
              ? "No materials match."
              : "Nothing to reorder."}
        </p>
      )}
    </Screen>
  );
}

export function PhoneMaterialDetail({ id }: { id: number }) {
  const { items, error } = useReorderList();
  const places = usePlaces();
  const arrivals = useArrivals();
  const { data: suppliers } = useQuery({ queryKey: ["suppliers"], queryFn: suppliersApi.list });
  const m = items?.find((i) => i.material.id === id)?.material;

  return (
    <Screen
      header={
        <Link to="/materials" className="flex h-11 items-center text-[15px] font-semibold text-blue-700">
          ‹ Materials
        </Link>
      }
    >
      {error && <ErrorBanner error={error} />}
      {!items && !error && <p className="text-slate-500">Loading…</p>}
      {items && !m && <p className="text-slate-500">This material is no longer in your list.</p>}
      {m && (
        <Detail
          material={m}
          place={places.get(m.id)}
          due={arrivals.get(m.id)}
          supplierSite={suppliers?.find((s) => s.id === m.default_supplier_id)?.website_url}
        />
      )}
    </Screen>
  );
}

function Detail({
  material: m,
  place,
  due,
  supplierSite,
}: {
  material: Material;
  place?: string;
  due?: string;
  supplierSite?: string | null;
}) {
  // The product's own page first: it lands on the thing to buy.
  const url = webUrl(m.product_url) ?? webUrl(supplierSite);
  const onOrder = Number(m.on_order_qty ?? 0) > 0;
  const rows = [
    ["On hand", quantity(m, m.current_qty)],
    ["Reorder level", quantity(m, m.reorder_threshold)],
    ["On order", onOrder ? `${quantity(m, m.on_order_qty)}${due ? `, due ${formatDayMonth(due)}` : ""}` : "Nothing"],
  ];
  const supplier = [
    m.lead_time_days ? `Usually ${m.lead_time_days} working days` : "",
    m.pack_size ? `pack of ${quantity(m, m.pack_size)}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const card = "block rounded-xl border border-slate-200 bg-white px-4 py-3";
  const supplierBody = (
    <>
      <span className="block text-[13px] font-semibold uppercase tracking-wide text-slate-500">Supplier</span>
      <span className="mt-1 block text-[15px] font-semibold">{m.default_supplier_name ?? "No supplier set"}</span>
      {supplier && <span className="block text-sm text-slate-500">{supplier}</span>}
      {url && <span className="mt-2 block text-[15px] font-semibold text-blue-700">Open supplier site ↗</span>}
    </>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <Swatch material={m} className="h-14 w-14" />
        <div className="min-w-0">
          <h1 className="text-xl font-semibold break-words">{m.name}</h1>
          <p className="text-sm text-slate-500">
            <span className="capitalize">{m.category}</span>
            {place && ` · ${place}`}
          </p>
        </div>
      </div>
      <div className={`rounded-xl p-4 ${tone(m)}`}>
        <p className="text-3xl font-bold">{coverLabel(m) ?? "No estimate"}</p>
        <p className="text-sm">
          {m.consumption_rate_per_week != null
            ? `at about ${quantity(m, m.consumption_rate_per_week)} a week`
            : "Not enough history to estimate weeks left"}
        </p>
      </div>
      <dl className="rounded-xl border border-slate-200 bg-white px-4 py-1">
        {rows.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-3 border-b border-slate-100 py-3 text-sm last:border-0">
            <dt className="text-slate-500">{label}</dt>
            <dd className="text-right font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {url ? (
        <a href={url} target="_blank" rel="noopener noreferrer" className={card}>
          {supplierBody}
        </a>
      ) : (
        <div className={card}>{supplierBody}</div>
      )}
    </div>
  );
}

function Screen({ header, children }: { header: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex h-dvh flex-col bg-slate-50 text-slate-900">
      {__DEV_EDITION__ && <DevEditionBanner />}
      <SampleWorkspaceBanner />
      <header className="border-b border-slate-200 px-4 pb-3 pt-2">
        <div className="mx-auto max-w-2xl">{header}</div>
      </header>
      <main className="flex-1 overflow-y-auto px-4 py-4">
        <div className="mx-auto max-w-2xl pb-8">{children}</div>
      </main>
    </div>
  );
}

function Swatch({ material: m, className }: { material: Material; className: string }) {
  const image = useMaterialImageUrl(m.image_path ? m.id : null, m.image_path ? m.updated_at : null);
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center overflow-hidden rounded-lg border border-slate-300 text-slate-300 ${className}`}
      style={!image && m.colour_hex ? { backgroundColor: m.colour_hex } : undefined}
    >
      {image ? <img src={image} alt="" className="h-full w-full object-cover" /> : !m.colour_hex && <LayersIcon />}
    </span>
  );
}

function Cover({ material: m, flagged }: { material: Material; flagged: boolean }) {
  const label = coverLabel(m);
  if (!label) return null;
  return <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold ${flagged ? tone(m) : "bg-slate-100 text-slate-700"}`}>{label}</span>;
}

/** One colour per material, shared by the list and the detail screen. */
function tone(m: Material): string {
  const low = isLowStock(m.current_qty, m.reorder_threshold);
  const status = m.stockout_status ?? "insufficient_data";
  if (Number(m.current_qty) <= 0 || (status === "insufficient_data" && low)) return STOCKOUT_BADGE_CLASS.critical;
  if (status !== "critical" && low) return STOCKOUT_BADGE_CLASS.warning;
  return STOCKOUT_BADGE_CLASS[status];
}

/** What's on the shelf, in weeks; failing a forecast, why it's flagged. */
function coverLabel(m: Material): string | null {
  const weeks = m.weeks_of_supply_on_hand ?? m.weeks_of_supply;
  if (weeks != null) return `${formatWeeksShort(weeks)} left`;
  if (Number(m.current_qty) <= 0) return "Out of stock";
  return isLowStock(m.current_qty, m.reorder_threshold) ? "Below level" : null;
}

function byUrgency(a: ReorderItem, b: ReorderItem): number {
  const weeks = ({ material: m }: ReorderItem) =>
    Number(m.weeks_of_supply_on_hand ?? m.weeks_of_supply ?? Number.MAX_SAFE_INTEGER);
  return weeks(a) - weeks(b) || a.material.name.localeCompare(b.material.name);
}

function quantity(m: Material, qty: string | null): string {
  return `${roundQty(qty, m.unit)} ${unitLabel(m.unit)}`.trim();
}

/** Where each material is mainly kept, for shops that use locations. */
function usePlaces(): Map<number, string> {
  const { data } = useQuery({ queryKey: ["location-summaries"], queryFn: locationsApi.summaries });
  const places = new Map<number, string>();
  for (const s of data ?? []) {
    if (s.material_id != null && s.primary_path) places.set(s.material_id, pathLabel(s.primary_path.slice(-2)));
  }
  return places;
}

/** The earliest expected date of what's still to come, per material. */
function useArrivals(): Map<number, string> {
  const { data } = useQuery({ queryKey: ["purchases"], queryFn: () => purchasesApi.list() });
  const arrivals = new Map<number, string>();
  for (const purchase of data ?? []) {
    const date = purchase.expected_arrival_date;
    if (!date) continue;
    for (const line of purchase.lines) {
      if (line.closed_at || Number(line.outstanding_qty) <= 0) continue;
      const earliest = arrivals.get(line.material_id);
      if (!earliest || date < earliest) arrivals.set(line.material_id, date);
    }
  }
  return arrivals;
}
