import type { ProductStored, VariantStored } from "../../api/locations";
import { qtyWithUnit } from "../../lib/format";
import { last, pathLabel } from "../../lib/locations";

/** What, if anything, wants doing about a variant's placements. A variant that has never been
 *  placed, on a product with no default, is simply not using locations and isn't flagged. */
export function attentionNote(v: VariantStored, hasDefault: boolean): string | null {
  const s = v.stored;
  if (Number(s.drift) > 0) return `${qtyWithUnit(s.drift, s.unit)} more placed than in stock`;
  if (Number(s.unassigned) > 0 && (hasDefault || s.placements.length > 0))
    return `${qtyWithUnit(s.unassigned, s.unit)} not put away`;
  if (s.replenish) return `${last(s.replenish.to_path)} is empty`;
  return null;
}

/** Worth a row of its own: differs from the default, or, with no default, has been placed. */
export function isException(stored: ProductStored, v: VariantStored): boolean {
  return stored.default_location_id != null ? !v.follows_default : v.stored.placements.length > 0;
}

export function placesLabel(v: VariantStored): string {
  const { placements, unit } = v.stored;
  if (placements.length === 0) return v.follows_default ? "At the default, none in stock" : "Not placed";
  return placements
    .map((p) => {
      const primary = placements.length > 1 && p.is_primary ? ", primary" : "";
      return `${pathLabel(p.location_path)} (${qtyWithUnit(p.qty, unit)}${primary})`;
    })
    .join(", ");
}
