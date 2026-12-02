import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useMemo, useState } from "react";
import { materialCategoriesApi } from "../../api/materialCategories";
import { materialsApi } from "../../api/materials";
import { productsApi } from "../../api/products";
import type {
  AttributeMaterialRule,
  AttributeQuantityRule,
  Material,
  MaterialCategory,
  MaterialUnit,
  PlatformConflictResolution,
  Product,
  SharedMaterialResolution,
  Variant,
  VariantAttributeSpec,
} from "../../api/types";
import { ErrorBanner } from "../common/ErrorBanner";
import { useEditableCopy } from "../../hooks/useEditableCopy";
import { useGuard } from "../../hooks/useUnsavedChangesGuard";
import { displayQty, isWholeNumberUnit, normalizeQtyForUnit } from "../../lib/format";
import { groupLabeller, groupMembers, noGroupReason } from "../../lib/substitutionGroups";
import { BulkBomAmendModal } from "./BulkBomAmendModal";
import { PlatformConflictDialog, platformConflictDetail } from "./PlatformConflictDialog";
import { SharedMaterialVariantsDialog, sharedMaterialDetail } from "./SharedMaterialVariantsDialog";

/**
 * The two questions a generate can come back with, carried together so answering the
 * second re-sends the answer already given to the first. The server asks about shared
 * materials before platform limits (the count depends on the first answer), so a run can
 * see both dialogs in turn — never both at once.
 */
interface GenerateResolutions {
  onSharedMaterial: SharedMaterialResolution;
  onPlatformConflict: PlatformConflictResolution;
}

const ASK_BOTH: GenerateResolutions = { onSharedMaterial: "ask", onPlatformConflict: "ask" };

interface MaterialRuleState {
  baseMaterialId: number;
  valueToMaterialId: Record<string, number>;
}

interface QuantityRuleState {
  baseMaterialId: number;
  valueToQty: Record<string, string>;
}

interface AttributeRow {
  name: string;
  valuesText: string;
  materialRules: MaterialRuleState[];
  quantityRules: QuantityRuleState[];
}

const emptyRow: AttributeRow = { name: "", valuesText: "", materialRules: [], quantityRules: [] };

function splitValues(valuesText: string): string[] {
  return valuesText
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
}

/** Distinct values in first-seen order, ignoring case so "pink" doesn't sit beside "Pink". */
function uniqueValues(values: string[]): string[] {
  const seen = new Set<string>();
  return values.filter((v) => {
    const key = v.toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function VariantAttributesEditor({ product }: { product: Product }) {
  const queryClient = useQueryClient();
  const guard = useGuard();
  const { data: colours } = useQuery({ queryKey: ["materials", "colours"], queryFn: materialsApi.listColours });
  const { data: bom } = useQuery({
    queryKey: ["products", product.id, "bom"],
    queryFn: () => productsApi.getBom(product.id),
  });
  const { data: materials } = useQuery({ queryKey: ["materials"], queryFn: materialsApi.list });
  const { data: categories } = useQuery({ queryKey: ["material-categories"], queryFn: materialCategoriesApi.list });
  const colourListId = useId();

  // Unusual among these editors: there is no saved server state to mirror. The attribute
  // NAMES come from the product, but the values and rules are pending input that is consumed
  // by "Generate variants" and then cleared. So the baseline is the seeded (empty-valued)
  // rows, and dirty means "there is unsubmitted input here".
  const seed = useMemo<AttributeRow[]>(() => {
    const existing = [product.variant_attribute1_name, product.variant_attribute2_name, product.variant_attribute3_name]
      .filter((n): n is string => !!n)
      .map((name) => ({ name, valuesText: "", materialRules: [], quantityRules: [] }));
    return existing.length > 0 ? existing : [emptyRow];
  }, [product.variant_attribute1_name, product.variant_attribute2_name, product.variant_attribute3_name]);

  const { value: rows, setValue: setRows, markSaved: markGenerated } = useEditableCopy<AttributeRow[]>({
    key: "variant-attributes",
    label: "Variant attributes",
    initial: [emptyRow],
    seed,
    seedKey: product.id,
  });
  const [showBulkAmend, setShowBulkAmend] = useState(false);

  // Shares the parent route's query key, so this resolves from cache rather than
  // costing a request of its own.
  const { data: variants } = useQuery({
    queryKey: ["products", product.id, "variants"],
    queryFn: () => productsApi.listVariants(product.id),
  });
  // null means "nobody has clicked yet, follow the default". Defaulting to collapsed
  // while the query is still in flight is deliberate: a product that turns out to have
  // variants must not flash the form open and then snap it shut.
  const [expandedOverride, setExpandedOverride] = useState<boolean | null>(null);
  const isExpanded = expandedOverride ?? (variants != null && variants.length === 0);
  const toggleExpanded = () => {
    // Collapsing unmounts the form, and this editor's pending input is never saved
    // anywhere until "Generate variants" consumes it — so it has to ask first.
    if (isExpanded) guard.attempt(() => setExpandedOverride(false), { prefix: "variant-attributes" });
    else setExpandedOverride(true);
  };

  // The values each attribute already has, read off the variants (there is no attribute
  // table — see services/variants._ATTRIBUTE_SLOTS). A row is matched to its slot by name,
  // not position, because rows can be removed or reordered while editing.
  const existingByName = useMemo(() => {
    const slots = [
      { name: product.variant_attribute1_name, pick: (v: Variant) => v.attribute1_value },
      { name: product.variant_attribute2_name, pick: (v: Variant) => v.attribute2_value },
      { name: product.variant_attribute3_name, pick: (v: Variant) => v.attribute3_value },
    ];
    const byName = new Map<string, string[]>();
    for (const slot of slots) {
      if (!slot.name) continue;
      const found = (variants ?? []).map(slot.pick).filter((v): v is string => !!v);
      byName.set(slot.name.trim().toLowerCase(), uniqueValues(found));
    }
    return byName;
  }, [variants, product.variant_attribute1_name, product.variant_attribute2_name, product.variant_attribute3_name]);

  const existingFor = (row: AttributeRow): string[] => existingByName.get(row.name.trim().toLowerCase()) ?? [];
  // What the server is sent: the values the attribute already has plus whatever is typed.
  // Generation builds the full cartesian product and skips combinations that exist, so
  // sending the existing values is what lets a single new one add only its new variants.
  const allValuesFor = (row: AttributeRow): string[] => uniqueValues([...existingFor(row), ...splitValues(row.valuesText)]);

  const hasAttributes = !!(
    product.variant_attribute1_name ||
    product.variant_attribute2_name ||
    product.variant_attribute3_name
  );

  // The first attempt always asks. If the server comes back with one of its 409s, the
  // matching dialog re-runs the same input with the user's answer.
  const generateMutation = useMutation({
    mutationFn: ({ onSharedMaterial, onPlatformConflict }: GenerateResolutions) => {
      const attributes: VariantAttributeSpec[] = rows
        .filter((r) => r.name.trim())
        .map((r) => ({
          name: r.name.trim(),
          values: allValuesFor(r),
          material_rules: r.materialRules
            .filter((mr) => Object.keys(mr.valueToMaterialId).length > 0)
            .map(
              (mr): AttributeMaterialRule => ({
                base_material_id: mr.baseMaterialId,
                value_to_material_id: mr.valueToMaterialId,
              })
            ),
          quantity_rules: r.quantityRules
            .filter((qr) => Object.keys(qr.valueToQty).length > 0)
            .map(
              (qr): AttributeQuantityRule => ({ base_material_id: qr.baseMaterialId, value_to_qty: qr.valueToQty })
            ),
        }));
      return productsApi.generateVariants(product.id, attributes, onSharedMaterial, onPlatformConflict);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["products", product.id, "variants"] });
      queryClient.invalidateQueries({ queryKey: ["products", product.id] });
      // Clears the pending input and the baseline together, so a completed generate leaves
      // nothing to warn about.
      markGenerated(rows.map((r) => ({ ...r, valuesText: "", materialRules: [], quantityRules: [] })));
    },
  });

  const sharedMaterial = sharedMaterialDetail(generateMutation.error);
  const platformConflict = platformConflictDetail(generateMutation.error);
  const askedWith = generateMutation.variables ?? ASK_BOTH;

  // "Generate" is an action, not a save: it needs something new to add (typed values), and
  // every named attribute needs values — existing ones count, so adding a Colour doesn't
  // mean retyping the Sizes.
  const namedRows = rows.filter((r) => r.name.trim());
  const canGenerate =
    namedRows.some((r) => splitValues(r.valuesText).length > 0) && namedRows.every((r) => allValuesFor(r).length > 0);

  const updateRow = (index: number, patch: Partial<AttributeRow>) => {
    setRows((prev) => prev.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  };

  const addRow = () => {
    if (rows.length >= 3) return;
    setRows((prev) => [...prev, emptyRow]);
  };

  const removeRow = (index: number) => setRows((prev) => prev.filter((_, i) => i !== index));

  const isColourAttribute = (name: string) => /^colou?r$/i.test(name.trim());

  return (
    <div className="flex flex-col gap-2 rounded bg-white p-4 shadow-sm">
      <button
        onClick={toggleExpanded}
        aria-expanded={isExpanded}
        className="flex items-center gap-2 self-start text-left text-sm font-medium"
      >
        <span aria-hidden="true" className="text-xs text-slate-400">
          {isExpanded ? "▾" : "▸"}
        </span>
        Variant attributes
        <span className="font-normal text-slate-500">: define attributes and generate variants</span>
      </button>

      {isExpanded && (
        <>
      {rows.map((row, i) => {
        const existing = existingFor(row);
        // Rule panels list existing values too, so a rule (Large uses 2x) can be restated for
        // the new variants — rules only ever apply to variants created in this call.
        const values = allValuesFor(row);
        return (
          <div key={i} className="flex flex-col gap-2 border-b border-slate-100 pb-3 last:border-0">
            <div className="flex flex-wrap items-end gap-2">
              <label className="flex flex-col gap-1">
                <span className="text-sm">Attribute name</span>
                <input
                  className="w-32 rounded border border-slate-300 px-2 py-1"
                  placeholder="Size, Colour…"
                  value={row.name}
                  onChange={(e) => updateRow(i, { name: e.target.value })}
                />
              </label>
              <label className="flex flex-col gap-1 flex-1">
                <span className="text-sm">
                  {existing.length > 0 ? "Add values (comma-separated)" : "Values (comma-separated)"}
                  {row.materialRules.length > 0 && ": derived from checked materials below"}
                </span>
                <input
                  className="w-full rounded border border-slate-300 px-2 py-1 disabled:bg-slate-50 disabled:text-slate-500"
                  placeholder={existing.length > 0 ? "New values to add" : "Small, Medium, Large"}
                  value={row.valuesText}
                  disabled={row.materialRules.length > 0}
                  onChange={(e) => updateRow(i, { valuesText: e.target.value })}
                  list={isColourAttribute(row.name) ? colourListId : undefined}
                />
              </label>
              <button onClick={() => removeRow(i)} className="text-red-600">
                Remove
              </button>
            </div>

            {existing.length > 0 && (
              <p className="text-xs text-slate-500">
                Already has: {existing.join(", ")}. Values you add create variants only for the new combinations —
                existing variants aren't changed.
              </p>
            )}

            {row.name.trim() && bom && bom.length > 0 && materials && categories && (
              <div className="flex flex-col gap-2 rounded border border-slate-200 bg-slate-50 p-2">
                <p className="text-xs font-medium text-slate-600">BOM rules for "{row.name.trim()}"</p>
                {existing.length > 0 && (
                  <p className="text-xs text-slate-500">
                    Rules apply only to the variants created now. If a new variant should match an existing value's
                    recipe (say Large uses more), set that value here too.
                  </p>
                )}
                {bom.map((line) => {
                  const baseMaterial = materials.find((m) => m.id === line.material_id);
                  if (!baseMaterial) return null;
                  const materialRule = row.materialRules.find((mr) => mr.baseMaterialId === line.material_id);
                  const quantityRule = row.quantityRules.find((qr) => qr.baseMaterialId === line.material_id);
                  const isDrivingValues = row.materialRules[0]?.baseMaterialId === line.material_id;

                  return (
                    <div
                      key={line.material_id}
                      className="flex flex-col gap-1 rounded border border-slate-200 bg-white p-2 text-sm"
                    >
                      <p className="font-medium">{baseMaterial.name}</p>
                      <label className="flex items-center gap-1 text-xs">
                        <input
                          type="checkbox"
                          checked={!!materialRule}
                          onChange={(e) => {
                            if (e.target.checked) {
                              const isFirst = row.materialRules.length === 0;
                              const members = groupMembers(baseMaterial, materials, categories).filter(
                                (m) => m.is_active || m.id === baseMaterial.id
                              );
                              const originalLabel =
                                members.length > 0
                                  ? groupLabeller(members, categories)(baseMaterial)
                                  : baseMaterial.colour || baseMaterial.name;
                              const newRule: MaterialRuleState = {
                                baseMaterialId: line.material_id,
                                valueToMaterialId: isFirst ? { [originalLabel]: baseMaterial.id } : {},
                              };
                              updateRow(i, {
                                materialRules: [...row.materialRules, newRule],
                                ...(isFirst ? { valuesText: originalLabel } : {}),
                              });
                            } else {
                              updateRow(i, {
                                materialRules: row.materialRules.filter((mr) => mr.baseMaterialId !== line.material_id),
                              });
                            }
                          }}
                        />
                        Material driven by this attribute
                      </label>
                      {materialRule && (
                        <MaterialRulePanel
                          baseMaterial={baseMaterial}
                          materials={materials}
                          categories={categories}
                          rule={materialRule}
                          isDrivingValues={isDrivingValues}
                          existingValues={values}
                          onChangeRule={(next) =>
                            updateRow(i, {
                              materialRules: row.materialRules.map((mr) =>
                                mr.baseMaterialId === line.material_id ? next : mr
                              ),
                            })
                          }
                          onDeriveValues={(valuesText) => updateRow(i, { valuesText })}
                        />
                      )}

                      <label className="flex items-center gap-1 text-xs">
                        <input
                          type="checkbox"
                          checked={!!quantityRule}
                          onChange={(e) => {
                            if (e.target.checked) {
                              updateRow(i, {
                                quantityRules: [
                                  ...row.quantityRules,
                                  { baseMaterialId: line.material_id, valueToQty: {} },
                                ],
                              });
                            } else {
                              updateRow(i, {
                                quantityRules: row.quantityRules.filter((qr) => qr.baseMaterialId !== line.material_id),
                              });
                            }
                          }}
                        />
                        Quantity driven by this attribute
                      </label>
                      {quantityRule && (
                        <QuantityRulePanel
                          baseLineQty={line.qty_required}
                          unit={baseMaterial.unit}
                          rule={quantityRule}
                          existingValues={values}
                          onChangeRule={(next) =>
                            updateRow(i, {
                              quantityRules: row.quantityRules.map((qr) =>
                                qr.baseMaterialId === line.material_id ? next : qr
                              ),
                            })
                          }
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
      {colours && (
        <datalist id={colourListId}>
          {colours.map((c) => (
            <option key={c} value={c} />
          ))}
        </datalist>
      )}
      <div className="flex gap-2">
        {rows.length < 3 && (
          <button onClick={addRow} className="rounded border border-slate-300 px-3 py-1.5 text-sm">
            + Add attribute
          </button>
        )}
        <button
          onClick={() => generateMutation.mutate(ASK_BOTH)}
          disabled={!canGenerate || generateMutation.isPending}
          className="rounded bg-slate-900 px-3 py-1.5 text-sm text-white disabled:cursor-not-allowed disabled:opacity-50"
        >
          Generate variants
        </button>
        {/* Only offered once attributes exist: amending targets an attribute value, so
            there is nothing to pick before variants have been generated. */}
        {hasAttributes && (
          <button
            onClick={() => setShowBulkAmend(true)}
            className="rounded border border-slate-300 px-3 py-1.5 text-sm"
            title="Correct a BOM override across every variant sharing an attribute value"
          >
            Bulk-edit BOM overrides
          </button>
        )}
      </div>
      {/* A 409 isn't an error to display, it's the question a dialog asks — so it's
          kept out of the banner. Cancelling clears it; the pending input stays put. */}
      <ErrorBanner error={sharedMaterial || platformConflict ? null : generateMutation.error} />
      {sharedMaterial && (
        <SharedMaterialVariantsDialog
          detail={sharedMaterial}
          busy={generateMutation.isPending}
          onResolve={(resolution) => generateMutation.mutate({ ...askedWith, onSharedMaterial: resolution })}
          onCancel={() => generateMutation.reset()}
        />
      )}
      {platformConflict && (
        <PlatformConflictDialog
          productId={product.id}
          detail={platformConflict}
          busy={generateMutation.isPending}
          onResolve={(resolution) => generateMutation.mutate({ ...askedWith, onPlatformConflict: resolution })}
          onCancel={() => generateMutation.reset()}
        />
      )}
      {showBulkAmend && <BulkBomAmendModal product={product} onClose={() => setShowBulkAmend(false)} />}
        </>
      )}
    </div>
  );
}

function MaterialRulePanel({
  baseMaterial,
  materials,
  categories,
  rule,
  isDrivingValues,
  existingValues,
  onChangeRule,
  onDeriveValues,
}: {
  baseMaterial: Material;
  materials: Material[];
  categories: MaterialCategory[];
  rule: MaterialRuleState;
  isDrivingValues: boolean;
  existingValues: string[];
  onChangeRule: (next: MaterialRuleState) => void;
  onDeriveValues: (valuesText: string) => void;
}) {
  const referencedIds = useMemo(() => new Set(Object.values(rule.valueToMaterialId)), [rule.valueToMaterialId]);
  // Filtered from the full list the editor already holds rather than fetched per type: the pool
  // is no longer always a material type (see substitutionGroups). Retired materials are dropped
  // (a deactivated spool must not resurface as a variant option) unless this rule already
  // points at one; sorted by what is actually displayed.
  const poolMembers = useMemo(
    () =>
      groupMembers(baseMaterial, materials, categories).filter(
        (m) => m.is_active || m.id === baseMaterial.id || referencedIds.has(m.id)
      ),
    [baseMaterial, materials, categories, referencedIds]
  );
  // Colours alone are not always unique within a type (a second brand bought because the
  // first ran out), so a colour that appears twice is shown with its full material name.
  // Non-colour materials are shown by name, minus the prefix the whole pool shares.
  const labelOf = useMemo(() => groupLabeller(poolMembers, categories), [poolMembers, categories]);
  const siblings = useMemo(
    () => [...poolMembers].sort((a, b) => labelOf(a).localeCompare(labelOf(b))),
    [poolMembers, labelOf]
  );

  const reason = noGroupReason(baseMaterial, categories);
  if (reason) return <p className="pl-4 text-xs text-amber-700">{reason}</p>;

  if (isDrivingValues) {
    const checkedIds = new Set(Object.values(rule.valueToMaterialId));
    const toggle = (material: Material) => {
      const next = { ...rule.valueToMaterialId };
      if (checkedIds.has(material.id)) {
        const key = Object.keys(next).find((k) => next[k] === material.id);
        if (key) delete next[key];
      } else {
        // The attribute value is normally the colour name. When another material already
        // owns that value, key on the full label instead so both can be ticked; otherwise
        // the second would silently replace the first.
        const label = labelOf(material);
        next[label] = material.id;
      }
      onChangeRule({ ...rule, valueToMaterialId: next });
      onDeriveValues(Object.keys(next).join(", "));
    };

    return (
      <div className="flex flex-wrap gap-2 pl-4">
        {siblings.map((m) => (
          <label key={m.id} className="flex items-center gap-1 text-xs">
            <input type="checkbox" checked={checkedIds.has(m.id)} onChange={() => toggle(m)} />
            {labelOf(m)}
            {m.id === baseMaterial.id && " (original)"}
          </label>
        ))}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1 pl-4">
      {existingValues.length === 0 && <p className="text-xs text-slate-400">Define this attribute's values first.</p>}
      {existingValues.map((value) => (
        <label key={value} className="flex items-center gap-2 text-xs">
          <span className="w-24">{value}</span>
          <select
            className="rounded border border-slate-300 px-1 py-0.5"
            value={rule.valueToMaterialId[value] ?? baseMaterial.id}
            onChange={(e) =>
              onChangeRule({
                ...rule,
                valueToMaterialId: { ...rule.valueToMaterialId, [value]: Number(e.target.value) },
              })
            }
          >
            {siblings.map((m) => (
              <option key={m.id} value={m.id}>
                {labelOf(m)}
              </option>
            ))}
          </select>
        </label>
      ))}
    </div>
  );
}

function QuantityRulePanel({
  baseLineQty,
  unit,
  rule,
  existingValues,
  onChangeRule,
}: {
  baseLineQty: string;
  unit: MaterialUnit;
  rule: QuantityRuleState;
  existingValues: string[];
  onChangeRule: (next: QuantityRuleState) => void;
}) {
  return (
    <div className="flex flex-col gap-1 pl-4">
      {existingValues.length === 0 && <p className="text-xs text-slate-400">Define this attribute's values first.</p>}
      {existingValues.map((value) => (
        <label key={value} className="flex items-center gap-2 text-xs">
          <span className="w-24">{value}</span>
          <input
            className="w-20 rounded border border-slate-300 px-1 py-0.5"
            inputMode={isWholeNumberUnit(unit) ? "numeric" : "decimal"}
            value={rule.valueToQty[value] ?? normalizeQtyForUnit(displayQty(baseLineQty), unit)}
            onBlur={(e) =>
              onChangeRule({
                ...rule,
                valueToQty: { ...rule.valueToQty, [value]: normalizeQtyForUnit(e.target.value, unit) },
              })
            }
            onChange={(e) => onChangeRule({ ...rule, valueToQty: { ...rule.valueToQty, [value]: e.target.value } })}
          />
        </label>
      ))}
    </div>
  );
}
