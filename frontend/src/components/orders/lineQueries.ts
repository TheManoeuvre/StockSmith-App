import type { QueryClient } from "@tanstack/react-query";

/** Everything an allocation change on an order line can move. */
export function invalidateAfterLineChange(queryClient: QueryClient) {
  for (const key of ["orders", "order-counts", "products", "materials", "dashboard-summary", "notifications"]) {
    queryClient.invalidateQueries({ queryKey: [key] });
  }
}
