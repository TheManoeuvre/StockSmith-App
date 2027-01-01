import {
  createFileRoute,
  Link,
  Outlet,
  useNavigate,
} from "@tanstack/react-router";
import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useState, type MouseEvent } from "react";
import { ordersApi, type OrderListFilter } from "../../api/orders";
import type { Order, OrderStatus } from "../../api/types";
import { CopyButton } from "../../components/common/CopyButton";
import { CsvImportExport } from "../../components/common/CsvImportExport";
import { FilterTabs } from "../../components/common/FilterTabs";
import { Th } from "../../components/common/ListTable";
import { formatMoney } from "../../lib/money";
import { formatDayMonth } from "../../lib/format";
import { maskBuyerName } from "../../lib/names";
import { effectiveDueDate, orderFulfilment } from "../../lib/orderFulfilment";
import { PLATFORM_COLORS, PLATFORM_LABELS } from "../../lib/platforms";
import { decodeHtmlEntities } from "../../lib/personalization";
import { HelpLink } from "../../components/help/HelpLink";
import { PAGE_HELP } from "../../lib/help";
import { usePacking } from "../../components/packing/usePacking";
import { canPack, isPacked } from "../../lib/packing";
import { EmptyState } from "../../components/common/EmptyState";
import { OpenPickLists, useOrderPicking } from "../../components/picking/OrderPicking";
import { ALREADY_PICKED } from "../../api/pickRuns";

/**
 * Pathless layout for /orders: the list lives here (not in index.tsx) so it stays mounted
 * and visible while `$orderId`/`new` render into the `<Outlet>` as a slide-over panel on top
 * of it — see components/common/DetailPanel.tsx. index.tsx is a trivial route now; this
 * component is what actually renders the list.
 */
export const Route = createFileRoute("/orders")({
  component: OrdersLayout,
});

export const ORDERS_PAGE_SIZE = 50;

type OrderTab = "awaiting" | "shipped" | "cancelled";

const STATUS_TABS: { id: OrderTab; label: string }[] = [
  { id: "awaiting", label: "Awaiting Shipment" },
  { id: "shipped", label: "Shipped" },
  { id: "cancelled", label: "Cancelled" },
];

export const STATUS_LABELS: Record<OrderStatus, string> = {
  pending: "Pending",
  allocated: "Allocated",
  shipped: "Shipped",
  cancelled: "Cancelled",
};

export const STATUS_CLASSES: Record<OrderStatus, string> = {
  pending: "bg-amber-100 text-amber-800",
  allocated: "bg-blue-100 text-blue-800",
  shipped: "bg-green-100 text-green-800",
  cancelled: "bg-slate-200 text-slate-600",
};

/** A terminal order has nothing left to fulfil — it drops out of "Awaiting shipment". */
function isDone(o: Order): boolean {
  return o.status === "shipped" || o.status === "cancelled";
}

/** Margin as a % of order value, or null when either figure is missing. */
function orderMarginPct(order: Order): number | null {
  const value = order.grand_total ?? order.subtotal;
  if (value == null || order.net_profit == null) return null;
  const v = Number(value);
  return v > 0 ? (Number(order.net_profit) / v) * 100 : null;
}

// The marketplace's due date — ship-by for most orders, collect-by for a Square collect
// order (see effectiveDueDate) — or "-" when nothing was reported (manual orders, and any
// synced order predating this field). A done order shows the date plain — the deadline no
// longer matters once it's shipped, collected, or cancelled.
function dueLabel(order: Order): string {
  const due = effectiveDueDate(order);
  if (!due) return "-";
  return formatDayMonth(due);
}

// Red once the deadline has passed on an order still awaiting fulfilment — the one state
// that actually needs chasing. Shipped/cancelled orders never render as overdue.
function dueTone(order: Order): string {
  const due = effectiveDueDate(order);
  if (isDone(order) || !due) return "text-slate-500";
  return new Date(due).getTime() < Date.now() ? "font-semibold text-red-600" : "text-slate-500";
}

function netProfitSub(order: Order): string {
  if (order.cogs_pending) return "COGS pending";
  if (order.postage_cost_missing) return "No postage cost";
  if (order.platform != null && order.payment_fees == null) return "Fees not reported";
  // Before shipping, postage cost is only the shipping profile's estimate (or not known
  // at all), not what the label actually cost — a margin on top of that reads as more
  // certain than it is, and is often overstated. Wait for the order to ship and freeze
  // in the real postage cost before putting a number on it.
  if (order.status !== "shipped") return "Before shipping";
  const pct = orderMarginPct(order);
  return pct == null ? "" : `${pct.toFixed(0)}% margin`;
}

function OrdersLayout() {
  // Background-import refresh lives in the root layout (useNavBadges) so it covers every page.
  return (
    <>
      <OrdersListContent />
      <Outlet />
    </>
  );
}

function OrdersListContent() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<OrderTab>("awaiting");
  const [page, setPage] = useState(0);
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");
  // A cross-tab filter chip, overriding the tab's own status filter: orders with several parcel
  // boxes nobody has confirmed, or orders the marketplace shipped that are still open here.
  const [filter, setFilter] = useState<OrderListFilter | null>(null);

  // Debounce the search box into the query key so a keystroke isn't a request, same as the
  // products list. A change to the effective term sends us back to page 0 — a later page of
  // the wider list is usually past the end of the narrower one.
  useEffect(() => {
    const trimmed = searchInput.trim();
    const t = setTimeout(() => {
      setQ(trimmed);
      setPage(0);
    }, 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  const { data, isLoading, error } = useQuery({
    queryKey: ["orders", filter ?? tab, page, q],
    queryFn: () =>
      ordersApi.list(ORDERS_PAGE_SIZE, page * ORDERS_PAGE_SIZE, filter ? undefined : tab, q, filter ?? undefined),
    placeholderData: keepPreviousData,
  });

  // Cheap per-tab totals for the tab strip and subtitle — kept off the ["orders", …] key so
  // useSiblingNav in the slide-over doesn't mistake a single-row count page for the sibling
  // sequence.
  const countQueries = useQueries({
    queries: STATUS_TABS.map(({ id }) => ({
      queryKey: ["order-counts", id],
      queryFn: () => ordersApi.list(1, 0, id).then((p) => p.total),
    })),
  });
  const [awaitingCount, shippedCount, cancelledCount] = countQueries.map(
    (q) => q.data,
  );
  const countFor = (id: OrderTab) =>
    ({ awaiting: awaitingCount, shipped: shippedCount, cancelled: cancelledCount })[id];
  // All three tabs empty: a shop with no orders at all, not just none awaiting.
  const noOrdersAtAll = awaitingCount === 0 && shippedCount === 0 && cancelledCount === 0;
  const total = data?.total ?? 0;
  // Cheap counts for the filter chips, off the ["orders", …] key like the tab counts above.
  const { data: boxCheckCount } = useQuery({
    queryKey: ["order-counts", "box-check"],
    queryFn: () => ordersApi.list(1, 0, undefined, undefined, "box-check").then((p) => p.total),
  });
  const { data: marketplaceShippedCount } = useQuery({
    queryKey: ["order-counts", "marketplace-shipped"],
    queryFn: () => ordersApi.list(1, 0, undefined, undefined, "marketplace-shipped").then((p) => p.total),
  });
  const toggleFilter = (next: OrderListFilter) => {
    setFilter((current) => (current === next ? null : next));
    setPage(0);
  };

  const actionMutation = useMutation({
    mutationFn: ({ id, kind }: { id: number; kind: "allocate" | "ship" }) =>
      kind === "ship" ? ordersApi.ship(id) : ordersApi.allocate(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      queryClient.invalidateQueries({ queryKey: ["order-counts"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    },
  });

  // Picking is offered only on the tab of orders still to send.
  const picking = useOrderPicking(tab === "awaiting");
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const selectable = tab === "awaiting" && picking.readiness?.ready != null;
  const packing = usePacking();
  const toggleChosen = (id: number) =>
    setChosen((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const changeTab = (id: string) => {
    setChosen(new Set());
    setTab(id as OrderTab);
    setPage(0);
  };

  if (isLoading) return <p>Loading orders…</p>;
  if (error) return <p className="text-red-600">{(error as Error).message}</p>;

  // The backend already returns rows in the right order for the active tab — soonest-due
  // first for "awaiting" (see list_orders), newest-placed first for "shipped"/"cancelled" —
  // so there's nothing left to re-sort client-side.
  const rows = data?.items ?? [];

  const renderRow = (order: Order) => (
    <OrderRow
      key={order.id}
      order={order}
      onOpen={(panelTab) =>
        navigate({
          to: "/orders/$orderId",
          params: { orderId: String(order.id) },
          search: panelTab ? { tab: panelTab } : {},
        })
      }
      onAction={(kind) => actionMutation.mutate({ id: order.id, kind })}
      pick={
        selectable
          ? {
              chosen: chosen.has(order.id),
              reason: picking.readiness?.excluded?.[order.id],
              toggle: () => toggleChosen(order.id),
              packable: canPack(order),
            }
          : undefined
      }
    />
  );

  // A selection can hold orders to pick, to pack or both; each button takes the ones it can.
  const chosenIds = [...chosen];
  const toPick = chosenIds.filter((id) => picking.readiness?.excluded?.[id] == null);
  const chosenRows = rows.filter((o) => chosen.has(o.id));
  const allPacked = chosenRows.length > 0 && chosenRows.every(isPacked);
  const barButton = "rounded bg-white px-3 py-1.5 font-semibold text-slate-900 disabled:opacity-50";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-semibold">Orders</h1>
            <HelpLink doc={PAGE_HELP.orders.doc} anchor={PAGE_HELP.orders.anchor} />
          </div>
          <p className="mt-0.5 text-[12.5px] text-slate-500">
            {awaitingCount ?? "…"} awaiting shipment · {shippedCount ?? "…"}{" "}
            shipped
          </p>
        </div>
        <div className="flex items-center gap-2">
          {tab === "awaiting" && (picking.readiness?.ready?.length ?? 0) > 0 && (
            <button
              type="button"
              disabled={picking.create.isPending}
              onClick={() => picking.create.mutate(null)}
              className="rounded border border-slate-300 bg-white px-4 py-2 text-sm font-medium"
            >
              Pick ready orders ({picking.readiness!.ready.length})
            </button>
          )}
          <CsvImportExport
            onExport={ordersApi.exportCsv}
            invalidateKey={["orders"]}
          />
          <Link
            to="/orders/new"
            className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white"
          >
            New order
          </Link>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <FilterTabs
          tabs={STATUS_TABS.map((t) => ({ id: t.id, label: t.label, count: countFor(t.id) }))}
          active={tab}
          onChange={changeTab}
        />
        <div className="flex flex-wrap items-center gap-2">
          {((boxCheckCount ?? 0) > 0 || filter === "box-check") && (
            <FilterChip
              active={filter === "box-check"}
              onClick={() => toggleFilter("box-check")}
              label="Needs box check"
              count={boxCheckCount}
            />
          )}
          {((marketplaceShippedCount ?? 0) > 0 || filter === "marketplace-shipped") && (
            <FilterChip
              active={filter === "marketplace-shipped"}
              onClick={() => toggleFilter("marketplace-shipped")}
              label="Store mismatch"
              count={marketplaceShippedCount}
              title="The marketplace shows these shipped, but they're still open here with their stock reserved."
            />
          )}
        </div>
        <input
          className="w-64 rounded border border-slate-300 px-2.5 py-1.5 text-sm"
          placeholder="Search order no., item, SKU, notes…"
          aria-label="Search orders"
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
        />
      </div>

      {tab === "awaiting" && <OpenPickLists runs={picking.runs} />}
      {picking.create.error && <p className="text-sm text-red-600">{(picking.create.error as Error).message}</p>}
      {chosen.size > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg bg-slate-900 px-3.5 py-2 text-sm text-white">
          <strong className="mr-auto">
            {chosen.size} order{chosen.size === 1 ? "" : "s"} selected
          </strong>
          <button
            type="button"
            disabled={picking.create.isPending || toPick.length === 0}
            onClick={() => picking.create.mutate(toPick)}
            className={barButton}
          >
            Create pick list
          </button>
          <button
            type="button"
            disabled={packing.printList.isPending}
            onClick={() => packing.printList.mutate({ ids: chosenIds, mode: "pages" })}
            className={barButton}
          >
            Print pack pages
          </button>
          <button
            type="button"
            disabled={packing.printList.isPending}
            onClick={() => packing.printList.mutate({ ids: chosenIds, mode: "compact" })}
            className={barButton}
          >
            Print compact sheet
          </button>
          <button
            type="button"
            disabled={packing.pack.isPending}
            onClick={() => packing.pack.mutate({ ids: chosenIds, packed: !allPacked })}
            className={barButton}
          >
            {allPacked ? "Undo packed" : "Mark packed"}
          </button>
          <button type="button" onClick={() => setChosen(new Set())} className="rounded px-2 py-1.5">
            Clear
          </button>
        </div>
      )}

      {packing.error && <p className="text-sm text-red-600">{(packing.error as Error).message}</p>}
      {packing.problems.length > 0 && (
        <p role="alert" className="text-sm text-amber-700">
          {packing.problems.join(" ")}
        </p>
      )}
      {packing.sheet}

      {noOrdersAtAll && (
        <EmptyState
          title="No orders yet"
          actions={
            <>
              <Link to="/settings" search={{ page: "stores-sync" }} className="font-medium text-slate-900 underline underline-offset-2">
                Connect a store
              </Link>
              <HelpLink doc="connecting-square">Connecting Square</HelpLink>
            </>
          }
        >
          Orders arrive here from connected stores — Square, Etsy or eBay — or you can add one by hand with{" "}
          <strong>New order</strong>. Each order reserves stock as soon as it arrives. A store imports orders from the
          day you connect it; if you have orders still to send, move its <strong>Import orders from</strong> date back.
        </EmptyState>
      )}
      <table className="w-full border-collapse overflow-hidden rounded-lg bg-white text-left text-[12.5px] shadow-sm">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/60">
            {selectable && <Th>Select</Th>}
            <Th>Order</Th>
            <Th>Channel</Th>
            <Th>Due</Th>
            <Th>Items</Th>
            <Th>Fulfilment</Th>
            <Th align="right">Value</Th>
            <Th align="right">Net profit</Th>
            <Th>{""}</Th>
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={selectable ? 9 : 8} className="p-6 text-center text-slate-500">
                {q ? `No orders match "${q}"` : "No orders"}
              </td>
            </tr>
          ) : (
            rows.map(renderRow)
          )}
        </tbody>
      </table>

      <div className="flex items-center justify-between text-sm text-slate-500">
        <span>
          {total === 0
            ? "No orders"
            : `Showing ${page * ORDERS_PAGE_SIZE + 1}–${Math.min(page * ORDERS_PAGE_SIZE + rows.length, total)} of ${total}`}
        </span>
        <div className="flex gap-2">
          <button
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            disabled={page === 0}
            className="rounded border border-slate-300 px-3 py-1.5 disabled:opacity-40"
          >
            Prev
          </button>
          <button
            onClick={() => setPage((p) => p + 1)}
            disabled={(page + 1) * ORDERS_PAGE_SIZE >= total}
            className="rounded border border-slate-300 px-3 py-1.5 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}

// A small filled star marks a personalized line item in the orders list — a glanceable,
// non-text cue that this order needs its customization text read before packing.
function PersonalizationIcon() {
  return (
    <svg width="9" height="9" viewBox="0 0 24 24" fill="currentColor">
      <path d="M12 2l2.9 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l7.1-1.01z" />
    </svg>
  );
}

function OrderRow({
  order,
  onOpen,
  onAction,
  pick,
}: {
  order: Order;
  pick?: { chosen: boolean; reason: string | undefined; toggle: () => void; packable: boolean };
  onOpen: (panelTab?: "pack") => void;
  onAction: (kind: "allocate" | "ship") => void;
}) {
  const fulfilment = orderFulfilment(order);
  const discount =
    order.discount_amount != null ? Number(order.discount_amount) : 0;
  const listPrice =
    discount > 0 && order.subtotal != null ? Number(order.subtotal) + discount : null;
  const marginPct = order.status === "shipped" ? orderMarginPct(order) : null;
  const netFg =
    order.net_profit != null && Number(order.net_profit) < 0
      ? "text-red-600"
      : marginPct != null && marginPct < 15
        ? "text-amber-700"
        : "";

  // Clicking anywhere on the row opens the slide-over; the action button (and any future
  // control) handles its own click.
  const openDetail = (e: MouseEvent<HTMLTableRowElement>) => {
    if ((e.target as HTMLElement).closest("a, button, input, select, label")) return;
    onOpen();
  };

  return (
    <tr
      onClick={openDetail}
      className={`cursor-pointer border-b border-slate-100 last:border-0 hover:bg-slate-50 ${order.status === "cancelled" ? "opacity-60" : ""}`}
    >
      {pick && (
        // The whole cell is the label, so a near miss on the box doesn't open the order.
        <td className="p-0 align-top" onClick={(e) => e.stopPropagation()}>
          <label className="flex justify-center p-2.5" title={pick.reason}>
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={pick.chosen}
              disabled={pick.reason != null && pick.reason !== ALREADY_PICKED && !pick.packable && !pick.chosen}
              onChange={pick.toggle}
              aria-label={`Select order ${order.external_order_id ?? order.id}`}
            />
          </label>
        </td>
      )}
      <td className="p-2 align-top">
        <div className="font-medium">
          {order.external_order_id ? `#${order.external_order_id}` : `#${order.id}`}
          {order.needs_box_check && (
            <span
              title={
                order.status === "shipped"
                  ? "Shipped with more than one parcel box recorded. Open the order to check it."
                  : "More than one parcel box. Shipping is blocked until you confirm which was used."
              }
              className="ml-1.5 rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10.5px] font-semibold text-amber-800"
            >
              Box check
            </span>
          )}
          {order.marketplace_shipped_at && (order.status === "pending" || order.status === "allocated") && (
            <span
              title={`${order.platform ? PLATFORM_LABELS[order.platform] : "The marketplace"} shows this order shipped, but it's still open here with its stock reserved. Open it to finish shipping.`}
              className="ml-1.5 rounded border border-red-300 bg-red-50 px-1.5 py-0.5 text-[10.5px] font-semibold text-red-800"
            >
              Shipped on {order.platform ? PLATFORM_LABELS[order.platform] : "marketplace"}
            </span>
          )}
        </div>
        <div className="text-[11px] text-slate-400">
          {maskBuyerName(order.buyer_name) ?? "-"}
        </div>
      </td>
      <td className="p-2 align-top">
        <span
          className={`rounded px-1.5 py-0.5 text-[10.5px] font-semibold ${
            order.platform
              ? PLATFORM_COLORS[order.platform].muted
              : "border border-slate-200 bg-slate-50 text-slate-600"
          }`}
        >
          {order.platform ? PLATFORM_LABELS[order.platform] : "Manual"}
        </span>
        {/* Only Square reports this today — see docs/plan-square-integration.md. */}
        {order.fulfilment_method && (
          <span className="ml-1 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10.5px] font-medium text-slate-600">
            {order.fulfilment_method === "collect" ? "Collect" : "Delivery"}
          </span>
        )}
      </td>
      <td className={`p-2 align-top ${dueTone(order)}`}>{dueLabel(order)}</td>
      <td className="p-2 align-top">
        {order.lines
          .filter((l) => l.ordered_qty > 0)
          .map((l) => (
            <div key={l.id} className="flex items-center gap-1.5 leading-tight">
              <span className="font-semibold tabular-nums text-slate-600">
                {l.ordered_qty}×
              </span>
              <span>
                {l.needs_mapping
                  ? `Unmapped: ${l.sku ?? "-"}`
                  : (l.product_name ?? "-")}
              </span>
              {l.variation_text && (
                <span
                  title={`Personalized: ${decodeHtmlEntities(l.variation_text)}`}
                  className="inline-flex shrink-0 items-center justify-center rounded-full bg-violet-100 p-0.5 text-violet-600"
                >
                  <PersonalizationIcon />
                </span>
              )}
            </div>
          ))}
      </td>
      <td className="p-2 align-top">
        <span
          className={`inline-flex items-center gap-1.5 font-semibold ${fulfilment.toneClass}`}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
          {fulfilment.label}
        </span>
        {pick?.reason && (pick.reason === ALREADY_PICKED || pick.reason.startsWith("On pick list") || fulfilment.label === "Awaiting packing") && (
          <div className="text-[11px] text-amber-700">{pick.reason}</div>
        )}
        {fulfilment.detail && (
          <div className="flex items-center gap-1 text-[11px] text-slate-500">
            <span>{fulfilment.detail}</span>
            {fulfilment.trackingNumber && (
              <span onClick={(e) => e.stopPropagation()}>
                <CopyButton value={fulfilment.trackingNumber} label="Copy tracking number" />
              </span>
            )}
          </div>
        )}
      </td>
      <td className="p-2 text-right align-top tabular-nums">
        {formatMoney(order.grand_total ?? order.subtotal, order.currency)}
        {listPrice != null && (
          <div className="text-[10.5px] text-slate-400">
            {formatMoney(String(listPrice), order.currency)} −{" "}
            {formatMoney(order.discount_amount, order.currency)} disc
          </div>
        )}
      </td>
      <td className={`p-2 text-right align-top font-semibold tabular-nums ${netFg}`}>
        {formatMoney(order.net_profit, order.currency)}
        {netProfitSub(order) && (
          <div className="text-[10.5px] font-normal text-slate-400">
            {netProfitSub(order)}
          </div>
        )}
      </td>
      <td className="p-2 text-right align-top">
        {fulfilment.action && (
          <button
            onClick={() => {
              const { kind } = fulfilment.action!;
              if (kind === "open") onOpen();
              else if (kind === "pack") onOpen("pack");
              else onAction(kind);
            }}
            className="rounded border border-slate-300 px-2.5 py-1 text-[11.5px] font-semibold hover:bg-slate-50"
          >
            {fulfilment.action.label}
          </button>
        )}
      </td>
    </tr>
  );
}

function FilterChip({
  active,
  onClick,
  label,
  count,
  title,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  count: number | undefined;
  title?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      title={title}
      onClick={onClick}
      className={`rounded border px-2.5 py-1.5 text-sm ${
        active ? "border-amber-400 bg-amber-100 text-amber-900" : "border-slate-300 bg-white text-slate-700"
      }`}
    >
      {label}
      {count != null ? ` (${count})` : ""}
    </button>
  );
}
