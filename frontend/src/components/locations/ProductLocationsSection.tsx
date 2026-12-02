import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { locationsApi, type VariantStored } from "../../api/locations";
import { qtyWithUnit } from "../../lib/format";
import { pathLabel } from "../../lib/locations";
import { ConfirmDialog } from "../common/ConfirmDialog";
import { ErrorBanner } from "../common/ErrorBanner";
import { HelpLink } from "../help/HelpLink";
import { LocationPicker } from "./LocationPicker";
import { StoredInSection } from "./StoredInSection";
import { useInvalidateLocations, useLocationTree } from "./useLocations";
import { useProductStored } from "./useProductStored";
import { attentionNote, isException, placesLabel } from "./productLocations";

const CARD = "flex flex-col gap-2 rounded-lg bg-white p-3.5 shadow-sm";
const SMALL_BTN = "rounded-md border border-slate-300 px-2.5 py-1 text-xs hover:bg-slate-50 disabled:opacity-50";

/**
 * A product's Locations tab. Without variants it is the one "Stored in" card. With variants it is
 * a default location plus only the variants that differ from it or need something doing, so a
 * product with dozens of variants kept together stays one card (docs/plan-locations.md §5.5).
 */
export function ProductLocationsSection({
  productId,
  productName,
  hasVariants,
}: {
  productId: number;
  productName: string;
  hasVariants: boolean;
}) {
  if (!hasVariants) return <StoredInSection item={{ product_id: productId }} itemName={productName} />;
  return <VariantLocations productId={productId} productName={productName} />;
}

function VariantLocations({ productId, productName }: { productId: number; productName: string }) {
  const { data: stored, error } = useProductStored(productId);
  const { data: tree } = useLocationTree();
  const invalidate = useInvalidateLocations();
  const [editing, setEditing] = useState<number | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [addVariant, setAddVariant] = useState<number | "">("");
  const [addLocation, setAddLocation] = useState<number | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);

  const setDefault = useMutation({
    mutationFn: (locationId: number | null) => locationsApi.setProductDefault(productId, locationId),
    onSuccess: invalidate,
  });
  const keep = useMutation({
    mutationFn: ({ ids, locationId }: { ids: number[]; locationId: number | null }) =>
      locationsApi.keepVariantsAt(productId, ids, locationId),
    onSuccess: () => {
      setAddVariant("");
      setAddLocation(null);
      setConfirmAll(false);
      invalidate();
    },
    onError: () => setConfirmAll(false),
  });

  if (error) return <ErrorBanner error={error} />;
  if (!stored || !Array.isArray(stored.variants)) return null;

  const rows = tree?.locations ?? [];
  const noLocationsYet = rows.filter((r) => !r.archived).length === 0;
  const hasDefault = stored.default_location_id != null;

  if (noLocationsYet) {
    return (
      <section className={CARD}>
        <p className="text-[12.5px] text-slate-500">
          No locations yet. <Link to="/locations" className="text-blue-700 hover:underline">Add a location</Link> to start
          keeping track of where things are.
        </p>
      </section>
    );
  }

  const note = (v: VariantStored) => attentionNote(v, hasDefault);
  const attention = stored.variants.filter((v) => note(v) != null);
  const exceptions = stored.variants.filter((v) => note(v) == null && isException(stored, v));
  const others = stored.variants.filter((v) => note(v) == null && !isException(stored, v));
  const atDefault = stored.variants.filter((v) => v.follows_default);
  const notAtDefault = stored.variants.filter((v) => !v.follows_default);
  const unitsAtDefault = atDefault.reduce((sum, v) => sum + Number(v.stored.placed), 0);

  const row = (v: VariantStored) => (
    <li key={v.variant_id} className="flex flex-col gap-2 border-t border-slate-100 py-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
        <span className="w-36 flex-none truncate" title={v.variant_name}>
          {v.variant_name}
        </span>
        <span className="min-w-0 flex-1 text-slate-500">
          {note(v) != null && <span className="mr-2 text-amber-800">{note(v)}</span>}
          {placesLabel(v)}
        </span>
        <button
          type="button"
          className={SMALL_BTN}
          aria-expanded={editing === v.variant_id}
          aria-label={`${editing === v.variant_id ? "Close" : "Edit"} ${v.variant_name}`}
          onClick={() => setEditing((e) => (e === v.variant_id ? null : v.variant_id))}
        >
          {editing === v.variant_id ? "Close" : "Edit"}
        </button>
        {hasDefault && !v.follows_default && (
          <button
            type="button"
            className={SMALL_BTN}
            disabled={keep.isPending}
            aria-label={`Use default for ${v.variant_name}`}
            title="Records all of this variant’s stock as being in the default location"
            onClick={() => keep.mutate({ ids: [v.variant_id], locationId: null })}
          >
            Use default
          </button>
        )}
      </div>
      {editing === v.variant_id && (
        <div className="rounded-lg border border-slate-200">
          <StoredInSection
            item={{ product_id: productId, variant_id: v.variant_id }}
            itemName={`${productName} — ${v.variant_name}`}
            variantLabel={v.variant_name}
          />
        </div>
      )}
    </li>
  );

  return (
    <div className="flex flex-col gap-3">
      <section className={CARD} aria-label="Default location">
        <div className="flex items-center gap-2">
          <h3 className="text-[13px] font-semibold">Default location</h3>
          <HelpLink doc="locations" anchor="default-location-for-a-product" />
          <span className="flex-1" />
          {hasDefault && (
            <button
              type="button"
              className="text-xs text-slate-500 hover:underline"
              disabled={setDefault.isPending}
              onClick={() => setDefault.mutate(null)}
            >
              Clear
            </button>
          )}
        </div>
        <LocationPicker
          rows={rows}
          value={stored.default_location_id}
          onChange={(id) => id != null && id !== stored.default_location_id && setDefault.mutate(id)}
          label="Default location"
        />
        <p className="text-xs text-slate-500">
          {hasDefault
            ? `${atDefault.length} of ${stored.variants.length} variants are kept here, ${qtyWithUnit(String(unitsAtDefault), "each")} in total.`
            : "Choose one to keep every variant that has no place yet there. Variants you’ve already placed stay where they are."}
        </p>
        <ErrorBanner error={setDefault.error} />
      </section>

      {attention.length > 0 && (
        <section className={`${CARD} ring-1 ring-amber-200`} aria-label="Needs attention">
          <h3 className="text-[13px] font-semibold">Needs attention</h3>
          <ul>{attention.map(row)}</ul>
        </section>
      )}

      <section className={CARD} aria-label={hasDefault ? "Kept somewhere else" : "Variants"}>
        <div className="flex items-center gap-2">
          <h3 className="text-[13px] font-semibold">{hasDefault ? "Kept somewhere else" : "Variants"}</h3>
          <span className="flex-1" />
          {hasDefault && notAtDefault.length > 1 && (
            <button type="button" className={SMALL_BTN} onClick={() => setConfirmAll(true)}>
              Move all to default
            </button>
          )}
        </div>
        {exceptions.length > 0 ? (
          <ul>{exceptions.map(row)}</ul>
        ) : (
          <p className="text-[12.5px] text-slate-500">
            {hasDefault ? "No variants are listed as kept anywhere else." : "No variants have a location yet."}
          </p>
        )}

        <div className="flex flex-col gap-2 border-t border-slate-100 pt-2">
          <p className="text-xs text-slate-500">
            {hasDefault ? "Set a different location for a variant" : "Set a location for a variant"}
          </p>
          <div className="flex flex-wrap items-start gap-2">
            <select
              aria-label="Variant to move"
              className="rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
              value={addVariant}
              onChange={(e) => setAddVariant(e.target.value === "" ? "" : Number(e.target.value))}
            >
              <option value="">Select variant…</option>
              {stored.variants.map((v) => (
                <option key={v.variant_id} value={v.variant_id}>
                  {v.variant_name}
                </option>
              ))}
            </select>
            <div className="min-w-48 flex-1">
              <LocationPicker rows={rows} value={addLocation} onChange={setAddLocation} label="Location for the variant" />
            </div>
            <button
              type="button"
              className="rounded bg-slate-900 px-3 py-1.5 text-sm text-white disabled:cursor-not-allowed disabled:opacity-50"
              disabled={addVariant === "" || addLocation == null || keep.isPending}
              onClick={() => keep.mutate({ ids: [Number(addVariant)], locationId: addLocation })}
            >
              Set
            </button>
          </div>
          <p className="text-xs text-slate-500">
            This records all of that variant’s stock as being there. To split it across places, use Edit.
          </p>
        </div>
        <ErrorBanner error={keep.error} />
      </section>

      {others.length > 0 && (
        <section className={CARD} aria-label="Other variants">
          <button
            type="button"
            className="self-start text-xs text-blue-700 hover:underline"
            aria-expanded={showAll}
            onClick={() => setShowAll((s) => !s)}
          >
            {showAll ? "Hide" : "Show"} {others.length} {hasDefault ? "kept at the default" : "not placed"}
          </button>
          {showAll && <ul>{others.map(row)}</ul>}
        </section>
      )}

      <ConfirmDialog
        open={confirmAll}
        title="Move all variants to the default?"
        tone="default"
        confirmLabel="Move all"
        busy={keep.isPending}
        onCancel={() => setConfirmAll(false)}
        onConfirm={() => keep.mutate({ ids: notAtDefault.map((v) => v.variant_id), locationId: null })}
        body={
          <p>
            All stock of {notAtDefault.length} variants will be recorded as being in{" "}
            <b>{pathLabel(stored.default_path ?? [])}</b>, replacing where they are now. Only do this if that’s where it really is.
          </p>
        }
      />
    </div>
  );
}
