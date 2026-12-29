import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { locationsApi, type ItemRef, type Split } from "../../api/locations";
import { displayQty } from "../../lib/format";
import { useInvalidateLocations, useLocationTree } from "./useLocations";

export interface PutAwayItem {
  ref: ItemRef;
  name: string;
  /** How much just arrived or was built. */
  qty: number;
  /** A build, so what it claimed for orders can be looked up. */
  buildId?: number;
  /** How much of it is already known to be for orders. */
  forOrders?: number;
}

/** "nothing" when it had already gone where it should, so no question was asked. */
export type PutAwayOutcome = "put" | "skipped" | "nothing";

const WHY = { awaiting: "For waiting orders", usual: "Usual place", overflow: "Overflow" } as const;

interface Row {
  location_id: number | null;
  qty: string;
  why: string;
}

const arrival = (i: PutAwayItem) => ({
  ...i.ref,
  qty: String(i.qty),
  build_id: i.buildId ?? null,
  for_orders: i.forOrders == null ? null : String(i.forOrders),
});

export const itemKey = (r: ItemRef) => `${r.material_id ?? ""}-${r.product_id ?? ""}-${r.variant_id ?? ""}`;

/** What a put-away screen needs, shared by the computer's dialog and the phone's screen. */
export function usePutAway(items: PutAwayItem[], onClose: (outcome: PutAwayOutcome) => void) {
  const invalidate = useInvalidateLocations();
  const queryClient = useQueryClient();
  const { data: tree } = useLocationTree();
  const plan = useQuery({
    // Opened straight after stock changed, so never answer from a cache.
    queryKey: ["split-preview", items.map(arrival)],
    queryFn: async () => {
      const splits = await locationsApi.previewSplit(items.map(arrival));
      // Awaiting Orders may have just been made, and the pickers need to know it.
      await queryClient.invalidateQueries({ queryKey: ["locations"] });
      return splits;
    },
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const splits = Array.isArray(plan.data) ? plan.data.filter((s) => s.ask) : null;
  const nothingToAsk = splits != null && splits.length === 0;

  useEffect(() => {
    if (nothingToAsk) onClose("nothing");
  }, [nothingToAsk, onClose]);

  const [edited, setEdited] = useState<Record<string, Row[]>>({});
  const [never, setNever] = useState<Record<string, boolean>>({});

  const rowsFor = (s: Split): Row[] =>
    edited[itemKey(s)] ??
    s.rows.map((r) => ({ location_id: r.location_id, qty: displayQty(r.qty), why: WHY[r.kind] }));
  const setRows = (s: Split, rows: Row[]) => setEdited((e) => ({ ...e, [itemKey(s)]: rows }));

  const saveNever = async () => {
    for (const s of splits ?? []) {
      if (never[itemKey(s)]) {
        await locationsApi.setAskToPutAway(
          { material_id: s.material_id, product_id: s.product_id, variant_id: s.variant_id },
          false,
        );
      }
    }
  };
  const done = (outcome: PutAwayOutcome) => {
    invalidate();
    onClose(outcome);
  };
  // "Not now", Escape and the close button all keep a ticked "don't ask": it was a clear answer.
  const dismiss = useMutation({ mutationFn: saveNever, onSuccess: () => done("skipped") });
  const close = () => (Object.values(never).some(Boolean) ? dismiss.mutate() : onClose("skipped"));
  const put = useMutation({
    mutationFn: async () => {
      await saveNever();
      const chosen = (splits ?? [])
        .filter((s) => !never[itemKey(s)])
        .map((s) => {
          const original = items.find((i) => itemKey(i.ref) === itemKey(s))!;
          return {
            ...arrival(original),
            rows: rowsFor(s)
              .filter((r) => r.location_id != null)
              .map((r) => ({ location_id: r.location_id!, qty: r.qty || "0" })),
          };
        })
        // Nothing chosen means leave it as it is, not move it out.
        .filter((i) => i.rows.length > 0);
      if (chosen.length) await locationsApi.applySplit(chosen);
      return chosen.length ? ("put" as const) : ("skipped" as const);
    },
    onSuccess: done,
  });

  const leftOver = (s: Split) =>
    Number(s.qty) - rowsFor(s).reduce((sum, r) => sum + (r.location_id != null ? Number(r.qty) || 0 : 0), 0);

  return { tree, plan, splits, nothingToAsk, rowsFor, setRows, leftOver, never, setNever, close, dismiss, put };
}
