import { stockChanges } from "../../lib/stockChange";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useCallback, useMemo, useState } from "react";
import { stockTakesApi } from "../../api/stockTakes";
import { AddFoundItemModal } from "../../components/locations/AddFoundItemModal";
import { useLocationTree } from "../../components/locations/useLocations";
import type { StockTakeDetail, StockTakeLine } from "../../api/types";
import { Badge } from "../../components/common/Badge";
import { ConfirmDialog } from "../../components/common/ConfirmDialog";
import { DetailPanel } from "../../components/common/DetailPanel";
import { ErrorBanner } from "../../components/common/ErrorBanner";
import { Stat } from "../../components/common/Stat";
import { StockTakeCsvPanel } from "../../components/stockTakes/StockTakeCsvPanel";
import {
  countedInGroup,
  groupLabel,
  groupLines,
} from "../../components/stockTakes/groupLines";
import { PhoneTakeClosed } from "../../components/stockTakes/PhoneTakeClosed";
import { CountScreen } from "../../components/stockTakes/CountScreen";
import {
  SlideOverManagedContext,
  useCommittableDirty,
  useDirtyRegistration,
  useDirtyRegistryApi,
  useManagedSave,
} from "../../hooks/useDirtyRegistry";
import { useDevice } from "../../hooks/useDevice";
import { useSiblingNav } from "../../hooks/useSiblingNav";
import { formatDayMonth, roundQty } from "../../lib/format";
import { formatAmount } from "../../lib/money";

export const Route = createFileRoute("/stock-takes/$stockTakeId")({
  component: StockTakeDetailRoute,
});

/** Counts as typed, keyed by line id. Strings because they're bound to text inputs — "" is
 * a cleared count, which is a different thing from "0". */
type CountForm = Record<number, string>;

/** Local-format date for the no-movement badge — a count date can be months old, so the
 * day-and-month form used elsewhere would be ambiguous here. */
function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString();
}

function toForm(take: StockTakeDetail | undefined): CountForm {
  if (!take) return {};
  return Object.fromEntries(
    take.lines.map((l) => [
      l.id,
      l.counted_qty === null ? "" : roundQty(l.counted_qty, l.unit),
    ]),
  );
}

// The footer replaces the inline Save-counts bar with one managed Save/Revert; the context
// is provided a layer above the body so the count-sheet's useManagedSave can read it.
function StockTakeDetailRoute() {
  return (
    <SlideOverManagedContext.Provider value={true}>
      <StockTakeDetailPage />
    </SlideOverManagedContext.Provider>
  );
}

function StockTakeDetailPage() {
  const { stockTakeId } = Route.useParams();
  const id = Number(stockTakeId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: take } = useQuery({
    queryKey: ["stock-takes", id],
    queryFn: () => stockTakesApi.get(id),
    // A phone may be counting this take while it is open here.
    refetchInterval: (query) => (query.state.data?.status === "open" ? 5000 : false),
  });
  const device = useDevice();
  const { prevId, nextId } = useSiblingNav(
    ["stock-takes"],
    id,
    (data) => data as { id: number }[] | undefined,
  );
  const closePanel = useCallback(
    () => navigate({ to: "/stock-takes" }),
    [navigate],
  );
  const goPrev = useCallback(
    () =>
      navigate({
        to: "/stock-takes/$stockTakeId",
        params: { stockTakeId: String(prevId) },
      }),
    [navigate, prevId],
  );
  const goNext = useCallback(
    () =>
      navigate({
        to: "/stock-takes/$stockTakeId",
        params: { stockTakeId: String(nextId) },
      }),
    [navigate, nextId],
  );
  const [confirmingApprove, setConfirmingApprove] = useState(false);
  const [confirmingAbandon, setConfirmingAbandon] = useState(false);
  const [addingFound, setAddingFound] = useState(false);
  const { data: locationTree } = useLocationTree();
  // Collapsed groups, by key. A two-hundred-line sheet is unusable as one list, and the
  // point of grouping it is to be able to work through one shelf at a time.
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  // The order is the server's — it arrives arranged, and re-sorting here would be a second
  // opinion that could disagree with the CSV someone printed. This only finds the headings.
  const groups = useMemo(() => groupLines(take?.lines ?? []), [take?.lines]);
  // Only what has been typed here. Every other line follows the server, so counts made on a
  // phone appear in this sheet and saving it cannot put old figures back over them.
  const [edits, setEdits] = useState<{ takeId: number; counts: CountForm }>({ takeId: id, counts: {} });
  const saved = useMemo(() => toForm(take), [take]);
  const typedHere = edits.takeId === id ? edits.counts : {};
  const counts: CountForm = { ...saved, ...typedHere };
  const changedIds = Object.keys(typedHere)
    .map(Number)
    .filter((lineId) => typedHere[lineId] !== saved[lineId]);
  useDirtyRegistration("count-sheet", "Stock take counts", changedIds.length > 0);
  const revertCounts = () => setEdits({ takeId: id, counts: {} });
  const setCount = (lineId: number, value: string) =>
    setEdits((prev) => ({
      takeId: id,
      counts: { ...(prev.takeId === id ? prev.counts : {}), [lineId]: value },
    }));

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["stock-takes", id] });
    queryClient.invalidateQueries({ queryKey: ["stock-takes"] });
    queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
  };

  const saveMutation = useMutation({
    mutationFn: () =>
      stockTakesApi.setLineCounts(
        id,
        (take?.lines ?? []).filter((l) => changedIds.includes(l.id)).map((l) => ({
          line_id: l.id,
          // "" clears the count back to "not counted" rather than storing a zero.
          counted_qty:
            (counts[l.id] ?? "").trim() === "" ? null : counts[l.id].trim(),
          notes: l.notes,
        })),
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(["stock-takes", id], updated);
      revertCounts();
      invalidate();
    },
  });
  useManagedSave("count-sheet", {
    save: () => saveMutation.mutate(),
    revert: revertCounts,
  });
  const { isDirty: committableDirty } = useCommittableDirty();
  const registry = useDirtyRegistryApi();

  const approveMutation = useMutation({
    mutationFn: () => stockTakesApi.approve(id),
    onSuccess: () => {
      setConfirmingApprove(false);
      invalidate();
    },
  });

  // Settling a flagged line moves real stock when "use the counted figure" is chosen, so
  // everything that reads quantities is refreshed, not just this take.
  const resolveMutation = useMutation({
    mutationFn: ({
      lineId,
      action,
    }: {
      lineId: number;
      action: "accept_counted" | "accept_system" | "reset";
    }) => stockTakesApi.resolveLine(id, lineId, action),
    onSuccess: () => {
      invalidate();
      queryClient.invalidateQueries({ queryKey: ["unresolved-variances"] });
      queryClient.invalidateQueries({ queryKey: ["materials"] });
      queryClient.invalidateQueries({ queryKey: ["products"] });
    },
  });

  const abandonMutation = useMutation({
    mutationFn: () => stockTakesApi.remove(id),
    onSuccess: () => {
      setConfirmingAbandon(false);
      // The take is gone — invalidate the list and dashboard, then leave the now-dead route.
      queryClient.invalidateQueries({ queryKey: ["stock-takes"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      navigate({ to: "/stock-takes" });
    },
  });

  if (!take) {
    return (
      <DetailPanel title="Loading…" onClose={closePanel}>
        <p className="text-slate-500">Loading…</p>
      </DetailPanel>
    );
  }

  const isOpen = take.status === "open";
  if (device.kind !== "desktop") return isOpen ? <CountScreen take={take} device={device} /> : <PhoneTakeClosed />;
  // A closed take can still hold flagged lines. They are settled right on the sheet so a
  // just-approved take can be cleared without leaving it; the Unresolved page stays as the
  // cross-take view.
  const showSettle =
    !isOpen && take.lines.some((l) => l.status === "conflict");
  const columnCount = 6 + (showSettle ? 1 : 0);
  const countedLines = take.lines.filter((l) => l.status === "counted");
  const pendingApproval = countedLines.length;
  // Split the counted lines by whether the number entered differs from the snapshot, so the
  // approve dialog can say what will actually be written rather than implying a no-op.
  const changingLines = countedLines.filter(
    (l) =>
      l.counted_qty !== null &&
      Number(l.counted_qty) !== Number(l.expected_qty),
  ).length;
  const confirmingLines = pendingApproval - changingLines;
  const changes = stockChanges(take.lines, counts);
  // A count by location moves stock between "in this place" and "not placed", so say separately
  // how many lines change the total.
  const stockChangingLines = countedLines.filter((l) => (changes.get(l.id) ?? 0) !== 0).length;
  const blanks = take.lines.filter(
    (l) => l.counted_qty === null && l.status === "pending",
  ).length;

  const productLines = take.lines.filter(
    (l) => l.product_id !== null || l.variant_id !== null,
  ).length;
  const appliedLines = take.lines.filter((l) => l.status === "applied").length;

  const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);
  const approveBody =
    pendingApproval === 0
      ? `Nothing has been counted, so approving closes the take without changing any stock. ` +
        `${blanks} blank ${plural(blanks, "line is", "lines are")} left alone.`
      : take.location_id != null
        ? `Approving sets each place to your count. Of ${pendingApproval} counted ` +
          `${plural(pendingApproval, "line", "lines")}, ${changingLines} ` +
          `${plural(changingLines, "changes", "change")} what a place holds and ${confirmingLines} ` +
          `${plural(confirmingLines, "confirms", "confirm")} it. Your total stock changes on ${stockChangingLines} of them: ` +
          `extra found is taken from stock you hadn't placed before it adds anything. ` +
          `${blanks} blank ${plural(blanks, "line is", "lines are")} left alone. Any line that moved since the take ` +
          `started, or is short with units allocated to open orders, is held for you to settle. The take closes either way.`
        : `Approving writes your counts to stock. Of ${pendingApproval} counted ` +
        `${plural(pendingApproval, "line", "lines")}, ${changingLines} ` +
        `${plural(changingLines, "adjusts", "adjust")} the recorded quantity and ${confirmingLines} ` +
        `${plural(confirmingLines, "confirms", "confirm")} it unchanged. ${blanks} blank ` +
        `${plural(blanks, "line is", "lines are")} left alone: not adjusted, not marked counted. ` +
        `Any line whose system stock has moved since the take started, or that has units allocated ` +
        `to open orders, is flagged for you to settle rather than adjusted automatically. The take ` +
        `closes either way.`;

  return (
    <DetailPanel
      title={`Stock take #${take.id}`}
      onClose={closePanel}
      onPrev={prevId ? goPrev : undefined}
      onNext={nextId ? goNext : undefined}
      footer={
        isOpen ? (
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <button
                onClick={() => setConfirmingApprove(true)}
                disabled={committableDirty}
                title={committableDirty ? "Save your counts first" : undefined}
                className="rounded border border-slate-300 px-3 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-50"
              >
                Review and approve
              </button>
              {take.location_id != null && (
                <button
                  type="button"
                  onClick={() => setAddingFound(true)}
                  className="rounded border border-slate-300 px-3 py-1.5 text-sm"
                >
                  Add an item found here
                </button>
              )}
              <button
                type="button"
                onClick={() => setConfirmingAbandon(true)}
                className="rounded border border-slate-300 px-3 py-1.5 text-sm text-red-700 hover:border-red-300 hover:bg-red-50"
              >
                Abandon stock take
              </button>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[12px] text-slate-500">
                {committableDirty ? "Unsaved changes" : "No changes"}
              </span>
              <button
                type="button"
                disabled={!committableDirty}
                onClick={() => registry.revertDirtyUnder("")}
                className="rounded border border-slate-300 px-3 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-50"
              >
                Revert
              </button>
              <button
                type="button"
                disabled={!committableDirty}
                onClick={() => registry.commitDirtyUnder("")}
                className="rounded bg-slate-900 px-4 py-1.5 text-sm text-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                Save counts
              </button>
            </div>
          </div>
        ) : undefined
      }
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-3">
          <p className="text-[12.5px] text-slate-500">
            {take.scope_description} · started {formatDayMonth(take.started_at)} ·{" "}
            {isOpen ? (
              <span className="text-amber-700">
                open {take.open_days} day{take.open_days === 1 ? "" : "s"}
              </span>
            ) : (
              <>closed {take.closed_at ? formatDayMonth(take.closed_at) : ""}</>
            )}
          </p>
          <div className="grid grid-cols-4 gap-3">
            <Stat
              label="Counted"
              value={`${take.completed_count} / ${take.line_count}`}
              sub={`${productLines} product · ${take.line_count - productLines} material`}
            />
            <Stat
              label={isOpen ? "To apply" : "Applied"}
              value={String(isOpen ? pendingApproval : appliedLines)}
              sub={isOpen ? "on approval" : "written to stock"}
            />
            <Stat
              label="Needs review"
              value={String(take.conflict_count)}
              sub="moved since snapshot"
              valueClassName={take.conflict_count > 0 ? "text-amber-700" : undefined}
            />
            <Stat
              label="Pending"
              value={String(take.pending_count)}
              sub="not counted yet"
            />
          </div>
        </div>

        {take.conflict_count > 0 && (
          <Link
            to="/stock-takes/unresolved"
            className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-800"
          >
            {take.conflict_count} line{take.conflict_count === 1 ? "" : "s"} flagged for review.{" "}
            {isOpen
              ? "They'll need settling once this take is approved"
              : "Settle them in the sheet below, or on Unresolved variances"}{" "}
            →
          </Link>
        )}

        {isOpen && <StockTakeCsvPanel stockTakeId={id} onImported={invalidate} />}
        {/* Scrolls inside its own container rather than pushing the page sideways — this
            is the widest table in the app. */}
        <div className="overflow-x-auto">
              <table className="w-full border-collapse overflow-hidden rounded-lg bg-white text-left text-[12.5px] shadow-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/60">
                    <th className="p-2">Item</th>
                    <th className="p-2 text-right">Expected</th>
                    <th className="p-2 text-right">Counted</th>
                    <th className="p-2 text-right">Delta</th>
                    <th
                      className="p-2 text-right"
                      title="The money at stake in each variance: delta × current unit cost"
                    >
                      Value
                    </th>
                    <th className="p-2">Status</th>
                    {showSettle && <th className="p-2">Settle</th>}
                  </tr>
                </thead>
                <tbody>
                  {groups.map((group) => {
                    const isCollapsed = collapsed.has(group.key);
                    const counted = countedInGroup(group, counts);
                    return (
                      <Fragment key={group.key}>
                        <tr className="border-b border-slate-200 bg-slate-50">
                          <th colSpan={columnCount} className="p-2 text-left font-medium">
                            <button
                              type="button"
                              onClick={() =>
                                setCollapsed((prev) => {
                                  const next = new Set(prev);
                                  if (next.has(group.key))
                                    next.delete(group.key);
                                  else next.add(group.key);
                                  return next;
                                })
                              }
                              className="flex w-full items-center gap-2 text-left"
                            >
                              <span className="text-slate-400">
                                {isCollapsed ? "▸" : "▾"}
                              </span>
                              <span className="text-xs uppercase tracking-wide text-slate-400">
                                {group.section}
                              </span>
                              <span>{groupLabel(group)}</span>
                              <span className="ml-auto text-xs font-normal text-slate-500">
                                counted {counted} of {group.lines.length}
                              </span>
                            </button>
                          </th>
                        </tr>
                        {!isCollapsed &&
                          group.lines.map((line) => {
                            const typed = (counts[line.id] ?? "").trim();
                            const liveDelta =
                              typed === ""
                                ? null
                                : Number(typed) - Number(line.expected_qty);
                            // Money at stake: what total stock changes by, priced at today's
                            // unit cost. On a count by location that can be less than the
                            // difference in the place. Null when there is nothing to price.
                            const change = changes.get(line.id) ?? null;
                            const liveValue =
                              change == null || line.unit_cost == null
                                ? null
                                : change * Number(line.unit_cost);
                            // Nothing has touched this item since it was last counted, so
                            // it should already be at the figure on the sheet. Tinted rather
                            // than hidden or reordered: it is still a line to count, just a
                            // quick one, and someone walking a shelf in the server's order
                            // shouldn't have the order changed under them.
                            const unmoved = line.unmoved_since;
                            return (
                              <tr
                                key={line.id}
                                className={`border-b border-slate-100 last:border-0 ${
                                  unmoved ? "bg-emerald-50/60" : ""
                                }`}
                              >
                                <td className="p-2 pl-6">
                                  {line.name}
                                  {line.found && (
                                    <span className="ml-2 rounded bg-blue-100 px-1.5 py-0.5 text-[11px] text-blue-800">
                                      found here
                                    </span>
                                  )}
                                  {unmoved && (
                                    <span
                                      className="ml-2 rounded bg-emerald-100 px-1.5 py-0.5 text-[11px] text-emerald-800"
                                      title="Nothing has moved this since it was last counted: no adjustment, delivery, build or order. Expect it to confirm the figure rather than change it."
                                    >
                                      no movement since {formatDate(unmoved)}
                                    </span>
                                  )}
                                </td>
                                <td className="p-2 text-right tabular-nums">
                                  {roundQty(line.expected_qty, line.unit)} {line.unit}
                                  {/* A real variance vs. a shelf that only looks short —
                                  belongs next to the number being compared. */}
                                  {line.allocated_qty_at_start !== null &&
                                    Number(line.allocated_qty_at_start) > 0 && (
                                      <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-[11px] text-amber-800">
                                        {roundQty(line.allocated_qty_at_start, line.unit)}{" "}
                                        picked for orders
                                      </span>
                                    )}
                                </td>
                                <td className="p-2 text-right">
                                  <input
                                    type="number"
                                    min="0"
                                    disabled={!isOpen}
                                    className="w-20 rounded border border-slate-300 px-2 py-1 text-right tabular-nums disabled:bg-slate-100"
                                    placeholder="-"
                                    value={counts[line.id] ?? ""}
                                    onChange={(e) =>
                                      setCount(line.id, e.target.value)
                                    }
                                  />
                                </td>
                                <td
                                  className={`p-2 text-right tabular-nums ${
                                    liveDelta == null || liveDelta === 0
                                      ? "text-slate-400"
                                      : "text-amber-700"
                                  }`}
                                >
                                  {liveDelta == null
                                    ? "-"
                                    : liveDelta > 0
                                      ? `+${roundQty(String(liveDelta), line.unit)}`
                                      : roundQty(String(liveDelta), line.unit)}
                                  {line.location_id != null && liveDelta != null && change != null && change !== liveDelta && (
                                    <span className="block text-[11px] text-slate-500">
                                      {change === 0
                                        ? "total stock unchanged"
                                        : `total stock +${roundQty(String(change), line.unit)}`}
                                    </span>
                                  )}
                                </td>
                                <td
                                  className={`p-2 text-right tabular-nums ${
                                    liveValue == null || liveValue === 0
                                      ? "text-slate-400"
                                      : liveValue < 0
                                        ? "text-red-700"
                                        : "text-amber-700"
                                  }`}
                                  title={
                                    line.unit_cost == null
                                      ? "No cost to value this with: it has no bill of materials"
                                      : undefined
                                  }
                                >
                                  {liveValue == null
                                    ? "-"
                                    : `${liveValue < 0 ? "−" : liveValue > 0 ? "+" : ""}${formatAmount(String(Math.abs(liveValue)))}`}
                                </td>
                                <td className="p-2">
                                  <StatusBadge status={line.status} />
                                </td>
                                {showSettle && (
                                  <td className="p-2">
                                    {line.status === "conflict" && (
                                      <div className="flex flex-wrap gap-1">
                                        {(
                                          [
                                            ["accept_counted", "Use count"],
                                            ["accept_system", "Keep system"],
                                            ["reset", "Recount"],
                                          ] as const
                                        ).map(([action, label]) => (
                                          <button
                                            key={action}
                                            type="button"
                                            disabled={resolveMutation.isPending}
                                            onClick={() =>
                                              resolveMutation.mutate({
                                                lineId: line.id,
                                                action,
                                              })
                                            }
                                            className="rounded border border-amber-300 bg-white px-2 py-0.5 text-[11px] disabled:opacity-50"
                                          >
                                            {label}
                                          </button>
                                        ))}
                                      </div>
                                    )}
                                  </td>
                                )}
                              </tr>
                            );
                          })}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>

        <ErrorBanner error={saveMutation.error} />
        <ErrorBanner error={approveMutation.error} />
        <ErrorBanner error={resolveMutation.error} />
        <ErrorBanner error={abandonMutation.error} />

        <ConfirmDialog
          open={confirmingApprove}
          title="Approve this stock take?"
          // Spells out what approving writes rather than implying a no-op: counted lines are
          // applied (some adjust a figure, some confirm it), blanks are left alone, and moved
          // or allocated lines are held back for review.
          body={approveBody}
          confirmLabel="Approve"
          busy={approveMutation.isPending}
          onConfirm={() => approveMutation.mutate()}
          onCancel={() => setConfirmingApprove(false)}
        />

        <ConfirmDialog
          open={confirmingAbandon}
          title="Abandon this stock take?"
          body={
            <p>
              This deletes the take and any counts entered so far
              {take.completed_count > 0
                ? ` (${take.completed_count} counted so far)`
                : ""}
              . Nothing is written to stock. This can't be undone.
            </p>
          }
          confirmLabel="Abandon"
          busy={abandonMutation.isPending}
          onConfirm={() => abandonMutation.mutate()}
          onCancel={() => setConfirmingAbandon(false)}
        />
        {addingFound && take.location_id != null && locationTree && (
          <AddFoundItemModal
            stockTakeId={id}
            rootId={take.location_id}
            rows={locationTree.locations}
            onClose={() => setAddingFound(false)}
            onAdded={() => {
              setAddingFound(false);
              invalidate();
            }}
          />
        )}
      </div>
    </DetailPanel>
  );
}

const STATUS_META: Record<
  StockTakeLine["status"],
  { label: string; cls: string }
> = {
  pending: { label: "Not counted", cls: "bg-slate-100 text-slate-500" },
  counted: { label: "Counted", cls: "bg-blue-100 text-blue-800" },
  applied: { label: "Auto-applied", cls: "bg-green-100 text-green-800" },
  conflict: { label: "Needs review", cls: "bg-amber-100 text-amber-800" },
  accepted_system: { label: "Kept system", cls: "bg-slate-100 text-slate-600" },
  skipped: { label: "Unchanged", cls: "bg-slate-100 text-slate-500" },
};

function StatusBadge({ status }: { status: StockTakeLine["status"] }) {
  const meta = STATUS_META[status];
  return <Badge className={meta.cls}>{meta.label}</Badge>;
}
