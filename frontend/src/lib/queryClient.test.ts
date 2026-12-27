import { QueryObserver } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { createQueryClient } from "./queryClient";

describe("createQueryClient", () => {
  // The bug: after a stock count correction, the Place dialog still offered the old quantity.
  it("refreshes where stock is kept after a write that never mentions locations", async () => {
    const queryClient = createQueryClient({ defaultOptions: { queries: { staleTime: 30_000 } } });
    let onHand = 72;
    const observer = new QueryObserver(queryClient, {
      queryKey: ["stored-in", { material_id: 1 }],
      queryFn: async () => ({ unassigned: onHand }),
    });
    const unsubscribe = observer.subscribe(() => {});
    await vi.waitFor(() => expect(observer.getCurrentResult().data).toEqual({ unassigned: 72 }));

    const correction = queryClient.getMutationCache().build(queryClient, {
      mutationFn: async () => {
        onHand = 51;
      },
    });
    await correction.execute(undefined);

    await vi.waitFor(() => expect(observer.getCurrentResult().data).toEqual({ unassigned: 51 }));
    unsubscribe();
  });
});
