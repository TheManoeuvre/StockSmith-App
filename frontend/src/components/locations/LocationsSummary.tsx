import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { locationsApi, type ProductStored, type StoredIn } from "../../api/locations";
import { pathLabel } from "../../lib/locations";
import { attentionNote, isException } from "./productLocations";
import { useProductStored } from "./useProductStored";

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function variantSummary(p: ProductStored): { text: string; attention: number } {
  const hasDefault = p.default_location_id != null;
  const attention = p.variants.filter((v) => attentionNote(v, hasDefault) != null).length;
  const listed = p.variants.filter((v) => isException(p, v)).length;
  if (p.default_path) {
    const differ = listed > 0 ? ` · ${plural(listed, "variant differs", "variants differ")}` : "";
    return { text: `${pathLabel(p.default_path)}${differ}`, attention };
  }
  return {
    text: listed > 0 ? `${plural(listed, "variant", "variants")} placed, no default location` : "Not stored anywhere yet",
    attention,
  };
}

function singleSummary(s: StoredIn): { text: string; attention: number } {
  const primary = s.placements.find((p) => p.is_primary) ?? s.placements[0];
  if (!primary) return { text: "Not stored anywhere yet", attention: 0 };
  const more = s.placements.length - 1;
  const wrong = Number(s.drift) > 0 || Number(s.unassigned) > 0 || Boolean(s.replenish);
  return {
    text: `${pathLabel(primary.location_path)}${more > 0 ? ` and ${plural(more, "other place", "other places")}` : ""}`,
    attention: wrong ? 1 : 0,
  };
}

/** The Stock tab's one line about where a product is kept; the Locations tab has the detail. */
export function LocationsSummary({ productId, hasVariants }: { productId: number; hasVariants: boolean }) {
  const variants = useProductStored(productId, hasVariants);
  const single = useQuery({
    queryKey: ["stored-in", { product_id: productId }],
    queryFn: () => locationsApi.storedIn({ product_id: productId }),
    enabled: !hasVariants,
  });
  // Renders nothing until a well-formed answer arrives, so it never gets in the way of the tab.
  const summary = hasVariants
    ? Array.isArray(variants.data?.variants) && variantSummary(variants.data)
    : Array.isArray(single.data?.placements) && singleSummary(single.data);
  if (!summary) return null;

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg bg-white p-3.5 text-[13px] shadow-sm">
      <span className="font-semibold">Stored in</span>
      <span className="min-w-0 flex-1">{summary.text}</span>
      {summary.attention > 0 && (
        <span className="text-amber-800">
          {hasVariants ? plural(summary.attention, "variant needs attention", "variants need attention") : "Needs attention"}
        </span>
      )}
      <Link
        to="/products/$productId"
        params={{ productId: String(productId) }}
        search={{ tab: "locations" }}
        className="text-blue-700 hover:underline"
      >
        Manage locations
      </Link>
    </div>
  );
}
