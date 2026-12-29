import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { materialsApi } from "../../api/materials";
import { purchasesApi, type ReceiptsInput } from "../../api/purchases";
import type { Material, Purchase, PurchaseLine } from "../../api/types";
import { formatDayMonth, normalizeQtyForUnit, roundQty, todayLocalISO, unitLabel } from "../../lib/format";
import { putAwayItemsFor } from "../../lib/putAway";
import { ErrorBanner } from "../common/ErrorBanner";
import type { PutAwayOutcome } from "../locations/usePutAway";
import { PurchaseStatusPill } from "../purchases/PurchaseStatusPill";
import { PhonePutAway } from "./PhonePutAway";
import { Screen } from "./Screen";

/** Something is still expected. A line closed short has nothing outstanding. */
export function isOpen(p: Purchase): boolean {
  return p.lines.some((l) => Number(l.outstanding_qty) > 0);
}

export function isOverdue(p: Purchase): boolean {
  return !!p.expected_arrival_date && p.expected_arrival_date < todayLocalISO();
}

// Noon, so a bare date can't slip to the day before west of Greenwich.
const day = (date: string) => formatDayMonth(date.length === 10 ? `${date}T12:00:00` : date);
const reference = (p: Purchase) => p.supplier_order_number ?? `Purchase #${p.id}`;
const supplierName = (p: Purchase) => p.supplier_name ?? "No supplier";

const HEADING = "mb-2 text-[13px] font-semibold uppercase tracking-wide text-slate-500";
const CARD = "rounded-xl border border-slate-200 bg-white p-3";
const FIELD = "h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-base";
const PRIMARY = "h-[52px] w-full rounded-xl bg-slate-900 text-base font-semibold text-white disabled:opacity-50";
const BACK = "flex h-11 items-center text-[15px] font-semibold text-blue-700";

function useMaterials() {
  const { data } = useQuery({ queryKey: ["materials"], queryFn: materialsApi.list });
  return new Map((data ?? []).map((m) => [m.id, m]));
}

function materialName(materials: Map<number, Material>, line: PurchaseLine): string {
  return materials.get(line.material_id)?.name ?? `Material #${line.material_id}`;
}

function amount(materials: Map<number, Material>, line: PurchaseLine, qty: string | number): string {
  const unit = materials.get(line.material_id)?.unit;
  return `${roundQty(qty, unit)} ${unit ? unitLabel(unit) : ""}`.trim();
}

export function PhonePurchases() {
  const { data, error } = useQuery({ queryKey: ["purchases"], queryFn: () => purchasesApi.list() });
  const materials = useMaterials();
  const [search, setSearch] = useState("");
  const needle = search.trim().toLowerCase();

  const open = (data ?? []).filter(isOpen);
  const found = open
    .filter((p) =>
      [supplierName(p), reference(p), ...p.tracking_numbers.map((t) => t.tracking_number)]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    )
    .sort((a, b) => (a.expected_arrival_date ?? "").localeCompare(b.expected_arrival_date ?? ""));
  const weekOut = new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10);
  const groups = [
    ["Overdue", found.filter(isOverdue)],
    ["Due soon", found.filter((p) => p.expected_arrival_date && !isOverdue(p) && p.expected_arrival_date <= weekOut)],
    ["Later", found.filter((p) => p.expected_arrival_date && p.expected_arrival_date > weekOut)],
    ["No date", found.filter((p) => !p.expected_arrival_date)],
  ] as const;

  return (
    <Screen
      header={
        <>
          <Link to="/" className={BACK}>
            ‹ Home
          </Link>
          <h1 className="mb-3 text-xl font-semibold">Purchases</h1>
          <input
            type="search"
            aria-label="Search purchases"
            placeholder="Supplier, order number or tracking"
            className={FIELD}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </>
      }
    >
      {error && <ErrorBanner error={error} />}
      {!data && !error && <p className="text-slate-500">Loading…</p>}
      {groups.map(
        ([title, rows]) =>
          rows.length > 0 && (
            <section key={title} className="mb-5">
              <h2 className={HEADING}>{title}</h2>
              <ul className="flex flex-col gap-2">
                {rows.map((p) => {
                  const lines = p.lines.filter((l) => Number(l.outstanding_qty) > 0);
                  const awaited = p.tracking_numbers.filter((t) => !t.delivered_at).length;
                  return (
                    <li key={p.id}>
                      <Link to="/purchases/$purchaseId" params={{ purchaseId: String(p.id) }} className={`block ${CARD}`}>
                        <span className="flex items-center justify-between gap-2">
                          <span className="min-w-0 text-[15px] font-semibold break-words">{supplierName(p)}</span>
                          <PurchaseStatusPill status={p.status} />
                        </span>
                        <span className="block text-[13px] text-slate-600">{reference(p)}</span>
                        <span className="block text-[13px] text-slate-600">
                          {materialName(materials, lines[0])}
                          {lines.length > 1 && `, ${lines.length - 1} more`}
                        </span>
                        <span className={`mt-1 block text-[13px] font-semibold ${isOverdue(p) ? "text-red-700" : ""}`}>
                          {p.expected_arrival_date
                            ? `${isOverdue(p) ? "⚑ " : ""}Due ${day(p.expected_arrival_date)}`
                            : "No expected date"}
                          {awaited > 0 && ` · ${awaited} parcel${awaited === 1 ? "" : "s"} awaited`}
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </section>
          ),
      )}
      {data && found.length === 0 && (
        <p className="py-6 text-center text-slate-500">
          {open.length === 0 ? "Nothing on order. Add purchases on your computer." : "No purchases match."}
        </p>
      )}
    </Screen>
  );
}

interface Row {
  line: PurchaseLine;
  name: string;
  text: string;
  qty: number;
  rest: number;
  notComing: boolean;
}

export function PhonePurchaseDetail({ id }: { id: number }) {
  const queryClient = useQueryClient();
  const materials = useMaterials();
  const { data: purchase, error } = useQuery({ queryKey: ["purchases", id], queryFn: () => purchasesApi.get(id) });
  const [step, setStep] = useState<"view" | "edit" | "review" | "done">("view");
  // Only what has been changed: an untouched line means "all that's outstanding".
  const [typed, setTyped] = useState<Record<number, string>>({});
  const [closed, setClosed] = useState<Record<number, boolean>>({});
  const [date, setDate] = useState(todayLocalISO);
  const [parcel, setParcel] = useState<string>();
  // Unset while the put-away question for the delivery just recorded is still open.
  const [putAway, setPutAway] = useState<PutAwayOutcome>();

  const invalidate = () => {
    for (const key of ["purchases", "materials", "suppliers", "dashboard-summary", "location-summaries"]) {
      queryClient.invalidateQueries({ queryKey: [key] });
    }
  };
  // The summary is kept with the request: once it succeeds the order no longer says what was outstanding.
  const receive = useMutation({
    mutationFn: ({ input }: { input: ReceiptsInput; rows: Row[] }) => purchasesApi.createReceipts(id, input),
    onSuccess: () => setStep("done"),
    // Refresh either way: a reply lost on the way back may still have been recorded.
    onSettled: invalidate,
  });

  const outstanding = purchase?.lines.filter((l) => Number(l.outstanding_qty) > 0) ?? [];
  const rows: Row[] = outstanding.map((line) => {
    const unit = materials.get(line.material_id)?.unit;
    const text = typed[line.id] ?? roundQty(line.outstanding_qty, unit);
    const qty = Number(text);
    const rest = Number((Number(line.outstanding_qty) - qty).toFixed(4));
    return { line, name: materialName(materials, line), text, qty, rest, notComing: rest > 0 && !!closed[line.id] };
  });
  const invalid = rows.some((r) => !(r.qty >= 0) || r.rest < 0);
  const nothing = !rows.some((r) => r.qty > 0 || r.notComing);
  const awaiting = purchase?.tracking_numbers.filter((t) => !t.delivered_at) ?? [];
  // Preselected only when there is no ambiguity, as on the computer.
  const parcelId = parcel ?? (awaiting.length === 1 ? String(awaiting[0].id) : "");
  const tracking = purchase?.tracking_numbers.find((t) => String(t.id) === parcelId);

  const start = () => {
    receive.reset();
    setTyped({});
    setClosed({});
    setParcel(undefined);
    setPutAway(undefined);
    setDate(todayLocalISO());
    setStep("edit");
  };
  const confirm = () =>
    receive.mutate({
      rows,
      input: {
        received_at: new Date(`${date}T12:00:00`).toISOString(),
        tracking_number_id: parcelId ? Number(parcelId) : null,
        lines: rows.filter((r) => r.qty > 0).map((r) => ({ line_id: r.line.id, qty: r.text })),
        close_line_ids: rows.filter((r) => r.notComing).map((r) => r.line.id),
      },
    });

  if (!purchase || step === "view") {
    return (
      <Screen
        header={
          <Link to="/purchases" className={BACK}>
            ‹ Purchases
          </Link>
        }
        footer={
          purchase &&
          outstanding.length > 0 && (
            <button type="button" className={PRIMARY} onClick={start}>
              Receive delivery
            </button>
          )
        }
      >
        {error && <ErrorBanner error={error} />}
        {!purchase && !error && <p className="text-slate-500">Loading…</p>}
        {purchase && <Overview purchase={purchase} materials={materials} />}
      </Screen>
    );
  }

  if (step === "done") {
    const sent = receive.variables!.rows;
    if (!putAway) {
      const arrived = sent.map((r) => ({ materialId: r.line.material_id, qty: r.qty }));
      const items = putAwayItemsFor(arrived, [...materials.values()]);
      // A delivery that only closed lines brought nothing to put away.
      if (items.length > 0) return <PhonePutAway items={items} onClose={setPutAway} />;
    }
    return (
      <Screen header={<h1 className="py-2 text-xl font-semibold">{reference(purchase)}</h1>}>
        <div role="status" className="rounded-xl border border-green-600 bg-green-50 p-4">
          <h2 className="text-xl font-semibold text-green-800">✓ Delivery recorded</h2>
          {sent.map(
            (r) =>
              r.qty > 0 && (
                <p key={r.line.id} className="mt-2 text-[15px]">
                  + {amount(materials, r.line, r.qty)} {r.name}
                </p>
              ),
          )}
        </div>
        <p className="my-3 text-[13px] text-slate-600">
          {isOpen(purchase) ? "The rest stays open on this order." : "Nothing else is expected on this order."}
          {putAway === "put" && " Put away. Anything you didn't place shows as Unassigned."}
          {putAway === "skipped" && " Not put away. You can do that later on your computer."}
        </p>
        <Link to="/purchases" className={`flex items-center justify-center ${PRIMARY}`}>
          Back to purchases
        </Link>
      </Screen>
    );
  }

  if (step === "review") {
    const free = rows.filter((r) => r.qty > 0 && Number(r.line.total_cost) === 0);
    const groups = [
      ["Adding to stock", "border-slate-200 bg-white", rows.filter((r) => r.qty > 0), "qty"],
      ["Still on order", "border-amber-300 bg-amber-50", rows.filter((r) => r.rest > 0 && !r.notComing), "rest"],
      ["Not coming, will be closed", "border-red-300 bg-red-50", rows.filter((r) => r.notComing), "rest"],
    ] as const;
    return (
      <Screen
        header={
          <>
            <button type="button" className={BACK} disabled={receive.isPending} onClick={() => setStep("edit")}>
              ‹ Change
            </button>
            <h1 className="text-xl font-semibold">Check and confirm</h1>
            <p className="text-[13px] text-slate-600">
              {[supplierName(purchase), reference(purchase), tracking?.tracking_number, day(date)]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </>
        }
        footer={
          <button type="button" className={PRIMARY} disabled={receive.isPending || invalid || nothing} onClick={confirm}>
            {receive.isPending ? "Recording…" : "Confirm delivery"}
          </button>
        }
      >
        {groups.map(
          ([title, colours, list, key]) =>
            list.length > 0 && (
              <section key={title} aria-label={title} className="mb-4">
                <h2 className={HEADING}>{title}</h2>
                <ul className={`rounded-xl border px-4 py-1 ${colours}`}>
                  {list.map((r) => (
                    <li key={r.line.id} className="flex justify-between gap-3 py-2 text-[15px]">
                      <span className="min-w-0 break-words">{r.name}</span>
                      <strong className="shrink-0 tabular-nums">{amount(materials, r.line, r[key])}</strong>
                    </li>
                  ))}
                </ul>
              </section>
            ),
        )}
        {free.length > 0 && (
          <p className="mb-4 rounded-xl bg-amber-50 p-3 text-sm text-amber-800">
            No cost on the order for {free.map((r) => r.name).join(", ")}. Add it on your computer first, or it's booked
            in at zero and pulls the average cost down.
          </p>
        )}
        {receive.error && (
          <>
            <ErrorBanner error={receive.error} />
            <p className="mt-2 text-sm text-slate-600">
              Before trying again, go back to the order and check it wasn't already recorded.
            </p>
            <Link to="/purchases" className={BACK}>
              Back to purchases
            </Link>
          </>
        )}
      </Screen>
    );
  }

  return (
    <Screen
      header={
        <>
          <button type="button" className={BACK} onClick={() => setStep("view")}>
            ‹ Cancel
          </button>
          <h1 className="text-xl font-semibold">Receive delivery</h1>
          <p className="text-[13px] text-slate-600">
            {supplierName(purchase)} · {reference(purchase)}
          </p>
        </>
      }
      footer={
        <button type="button" className={PRIMARY} disabled={invalid || nothing || !date} onClick={() => setStep("review")}>
          Review delivery
        </button>
      }
    >
      <div className="flex flex-col gap-3">
        {purchase.tracking_numbers.length > 0 && (
          <label className="flex flex-col gap-1 text-[13px] text-slate-600">
            Parcel
            <select className={FIELD} value={parcelId} onChange={(e) => setParcel(e.target.value)}>
              <option value="">Not tracked / not sure</option>
              {purchase.tracking_numbers.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.tracking_number}
                  {t.carrier ? ` (${t.carrier})` : ""}
                  {t.delivered_at ? " – already delivered" : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="flex flex-col gap-1 text-[13px] text-slate-600">
          Received on
          <input type="date" className={FIELD} value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <h2 className={`${HEADING} mt-1`}>Check what arrived</h2>
        {rows.map((row) => (
          <LineCard
            key={row.line.id}
            row={row}
            materials={materials}
            onQty={(v) => setTyped((t) => ({ ...t, [row.line.id]: v }))}
            onNotComing={(v) => setClosed((c) => ({ ...c, [row.line.id]: v }))}
          />
        ))}
      </div>
    </Screen>
  );
}

function LineCard({
  row,
  materials,
  onQty,
  onNotComing,
}: {
  row: Row;
  materials: Map<number, Material>;
  onQty: (qty: string) => void;
  onNotComing: (notComing: boolean) => void;
}) {
  const { line, name, text, qty, rest } = row;
  const unit = materials.get(line.material_id)?.unit;
  const max = Number(line.outstanding_qty);
  const set = (n: number) => onQty(roundQty(Math.min(max, Math.max(0, n)), unit));
  const step = "h-12 w-12 rounded-xl border border-slate-300 bg-white text-2xl";
  return (
    <div role="group" aria-label={name} className={CARD}>
      <span className="block text-[15px] font-semibold break-words">{name}</span>
      <span className="block text-[13px] text-slate-600">{amount(materials, line, max)} outstanding</span>
      <div className="mt-2 flex items-center gap-2">
        <button type="button" aria-label="One fewer" className={step} onClick={() => set(qty - 1)}>
          −
        </button>
        <input
          type="text"
          inputMode="decimal"
          aria-label="Quantity received"
          className="h-12 w-24 rounded-xl border border-slate-300 text-center text-xl font-semibold"
          value={text}
          onFocus={(e) => e.target.select()}
          onChange={(e) => onQty(e.target.value.replace(",", "."))}
          onBlur={(e) => onQty(normalizeQtyForUnit(e.target.value, unit))}
        />
        <button type="button" aria-label="One more" className={step} onClick={() => set(qty + 1)}>
          +
        </button>
        <button type="button" className="ml-auto h-12 px-2 text-sm font-semibold text-blue-700" onClick={() => set(0)}>
          None
        </button>
      </div>
      {rest === 0 && <p className="mt-2 text-[13px] font-semibold text-green-800">✓ All arrived</p>}
      {(rest < 0 || !(qty >= 0)) && (
        <p role="alert" className="mt-2 text-[13px] font-semibold text-red-700">
          {rest < 0 ? "More than is outstanding. If extra arrived, change the order on your computer." : "Enter a number."}
        </p>
      )}
      {rest > 0 && (
        <>
          <p className="mb-1 mt-2 text-[13px] font-semibold text-amber-800">
            What about the other {amount(materials, line, rest)}?
          </p>
          <div className="flex gap-1 rounded-xl bg-slate-200 p-1">
            {(
              [
                [false, "Still coming"],
                [true, "Not coming"],
              ] as const
            ).map(([value, label]) => (
              <button
                key={label}
                type="button"
                aria-pressed={row.notComing === value}
                className={`h-11 flex-1 rounded-lg text-sm font-semibold ${row.notComing === value ? "bg-white" : ""}`}
                onClick={() => onNotComing(value)}
              >
                {label}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function Overview({ purchase, materials }: { purchase: Purchase; materials: Map<number, Material> }) {
  const toCome = purchase.lines.filter((l) => Number(l.outstanding_qty) > 0);
  const closed = purchase.lines.filter((l) => l.closed_at);
  const received = purchase.lines
    .flatMap((line) => line.receipts.map((receipt) => ({ line, receipt })))
    .sort((a, b) => b.receipt.received_at.localeCompare(a.receipt.received_at));
  return (
    <>
      <div className="flex items-center justify-between gap-2">
        <h1 className="min-w-0 text-xl font-semibold break-words">{supplierName(purchase)}</h1>
        <PurchaseStatusPill status={purchase.status} />
      </div>
      <p className="mb-4 text-[13px] text-slate-600">
        {reference(purchase)} · ordered {day(purchase.order_date)}
        {purchase.expected_arrival_date && ` · due ${day(purchase.expected_arrival_date)}`}
      </p>
      {toCome.length > 0 && (
        <section className="mb-4">
          <h2 className={HEADING}>Still to come</h2>
          <ul className="flex flex-col gap-2">
            {toCome.map((l) => (
              <li key={l.id} className={`flex items-center justify-between gap-3 ${CARD}`}>
                <span className="min-w-0">
                  <span className="block text-[15px] font-semibold break-words">{materialName(materials, l)}</span>
                  <span className="block text-[13px] text-slate-600">
                    {amount(materials, l, l.received_qty)} of {amount(materials, l, l.qty)} received
                  </span>
                </span>
                <strong className="shrink-0 tabular-nums">{amount(materials, l, l.outstanding_qty)}</strong>
              </li>
            ))}
          </ul>
        </section>
      )}
      {purchase.tracking_numbers.length > 0 && (
        <section className="mb-4">
          <h2 className={HEADING}>Parcels</h2>
          <ul className="flex flex-col gap-2">
            {purchase.tracking_numbers.map((t) => (
              <li key={t.id} className={CARD}>
                <span className="block text-sm font-semibold break-all">{t.tracking_number}</span>
                <span className="block text-[13px] text-slate-600">
                  {t.carrier && `${t.carrier} · `}
                  {t.delivered_at ? `delivered ${day(t.delivered_at)}` : "awaited"}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {received.length > 0 && (
        <section className="mb-4">
          <h2 className={HEADING}>Already received</h2>
          <ul className={`text-[13px] text-slate-600 ${CARD}`}>
            {received.map(({ line, receipt }) => (
              <li key={receipt.id} className="py-0.5">
                {day(receipt.received_at)} · {amount(materials, line, receipt.qty)} {materialName(materials, line)}
              </li>
            ))}
          </ul>
        </section>
      )}
      {closed.length > 0 && (
        <section>
          <h2 className={HEADING}>Not coming</h2>
          <ul className={`text-[13px] text-slate-600 ${CARD}`}>
            {closed.map((l) => (
              <li key={l.id} className="py-0.5">
                {materialName(materials, l)}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
