import { useQuery } from "@tanstack/react-query";
import { locationsApi } from "../../api/locations";

/** Where every variant of a product is kept. Keyed under "stored-in" so anything that places or
 *  moves stock refreshes it; refetched on mount because builds and sales change it too. */
export function useProductStored(productId: number, enabled = true) {
  return useQuery({
    queryKey: ["stored-in", "product", productId],
    queryFn: () => locationsApi.productStored(productId),
    refetchOnMount: "always",
    enabled,
  });
}
