import { useMutation, useQueryClient } from "@tanstack/react-query";
import { packingApi } from "../../api/packing";
import { usePackPrint, type PackPrintMode } from "./PackPrint";

/** Marking orders packed and printing their pack list, wherever it's offered. */
export function usePacking() {
  const queryClient = useQueryClient();
  const { print, sheet } = usePackPrint();
  const pack = useMutation({
    mutationFn: ({ ids, packed }: { ids: number[]; packed: boolean }) => packingApi.setPacked(ids, packed),
    // Under "orders": the list, its order, pick readiness and the phone's pack list.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["orders"] }),
  });
  const printList = useMutation({
    mutationFn: ({ ids }: { ids: number[]; mode: PackPrintMode }) => packingApi.list(ids),
    onSuccess: (result, { mode }) => {
      if (result.orders.length > 0) print({ orders: result.orders, mode });
    },
  });
  const problems = [...(pack.data?.problems ?? []), ...(printList.data?.problems ?? [])];
  return {
    pack,
    printList,
    sheet,
    problems,
    error: pack.error ?? printList.error,
  };
}
