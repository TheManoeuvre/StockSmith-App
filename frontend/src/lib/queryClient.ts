import { MutationCache, QueryClient, type QueryClientConfig } from "@tanstack/react-query";
import { invalidateLocations } from "../components/locations/useLocations";

/**
 * The app's query client. Location views (where stock is, and how much of it isn't placed) are
 * worked out from stock totals, so almost any write can change them: a count correction, a build,
 * a delivery, a shipped order, a stock take. Refreshing them after every write here means no
 * screen has to remember to. It runs on failure too, since a multi-step write can half succeed.
 */
export function createQueryClient(config: Omit<QueryClientConfig, "mutationCache"> = {}) {
  const queryClient: QueryClient = new QueryClient({
    ...config,
    mutationCache: new MutationCache({
      // Not returned: a mutation shouldn't stay pending while location views refetch.
      onSettled: () => invalidateLocations(queryClient),
    }),
  });
  return queryClient;
}
