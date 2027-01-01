import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { manufacturersApi } from "../../api/manufacturers";
import { suppliersApi } from "../../api/suppliers";
import { materialCategoriesApi } from "../../api/materialCategories";
import { materialTypesApi } from "../../api/materialTypes";
import { productCategoriesApi } from "../../api/productCategories";
import { coloursApi } from "../../api/colours";
import { fileTypesApi } from "../../api/assets";
import type { FileType } from "../../api/types";
import { useGuard } from "../../hooks/useUnsavedChangesGuard";
import { materialUnitsApi } from "../../api/materialUnits";
import { useMaterialUnits } from "../../hooks/useMaterialUnits";
import { HelpLink } from "../help/HelpLink";
import { ReferenceDataTable } from "../reference/ReferenceDataTable";
import { SupplierLogo } from "../suppliers/SupplierLogo";
import { SupplierLogoEditor } from "../suppliers/SupplierLogoEditor";

type ListId =
  | "manufacturers"
  | "suppliers"
  | "material-types"
  | "material-categories"
  | "material-units"
  | "product-categories"
  | "colours"
  | "file-types";

interface ListDef {
  id: ListId;
  label: string;
  navDescription: string;
  queryKey: readonly [string];
  list: () => Promise<{ id: number }[]>;
  render: () => ReactNode;
}

/**
 * A master/detail replacement for what used to be a stack of full-width reference-data tables.
 * The underlying editing surface (ReferenceDataTable) is unchanged — this just adds a way to
 * pick which table you're looking at, and a count badge so the choice is informed.
 */
export function ListsMasterDetail() {
  const [activeId, setActiveId] = useState<ListId>("manufacturers");
  const guard = useGuard();
  const { units } = useMaterialUnits();

  const lists: ListDef[] = [
    {
      id: "manufacturers",
      label: "Manufacturers",
      navDescription: "Who makes a material.",
      queryKey: ["manufacturers"],
      list: manufacturersApi.list,
      render: () => (
        <ReferenceDataTable
          title="Manufacturers"
          description="Who makes a material. Renaming one updates every material that uses it."
          segment="manufacturers"
          queryKey={["manufacturers"]}
          api={{
            list: manufacturersApi.list,
            create: manufacturersApi.findOrCreate,
            update: manufacturersApi.update,
            remove: manufacturersApi.remove,
            merge: manufacturersApi.merge,
          }}
          fields={[
            { key: "name", label: "Name" },
            { key: "website_url", label: "Website", type: "url", placeholder: "https://…" },
          ]}
          usageLabel={(n) => `${n} material${n === 1 ? "" : "s"}`}
        />
      ),
    },
    {
      id: "suppliers",
      label: "Suppliers",
      navDescription: "Who you buy from. Carries its own lead time, which forecasting uses.",
      queryKey: ["suppliers"],
      list: suppliersApi.list,
      render: () => (
        <ReferenceDataTable
          title="Suppliers"
          description="Who you buy from. Renaming one updates every material and purchase that uses it. A website address fetches the supplier's icon as its logo on purchases; upload a logo to override it. Default lead time feeds the materials time-to-stockout forecast: leave it blank to use the shop-wide default."
          segment="suppliers"
          queryKey={["suppliers"]}
          api={{
            list: suppliersApi.list,
            create: suppliersApi.findOrCreate,
            update: suppliersApi.update,
            remove: suppliersApi.remove,
            merge: suppliersApi.merge,
          }}
          fields={[
            { key: "name", label: "Name" },
            { key: "website_url", label: "Website", type: "url", placeholder: "https://…" },
            {
              key: "default_lead_time_days",
              label: "Default lead time (business days)",
              type: "number",
              placeholder: "Shop default",
            },
          ]}
          usageLabel={(n) => `${n} record${n === 1 ? "" : "s"}`}
          rowLeading={(row) => (
            <SupplierLogo supplierId={row.id} updatedAt={row.logo_updated_at} className="h-5 w-5" />
          )}
          expandedExtras={({ row }) => <SupplierLogoEditor supplier={row} />}
        />
      ),
    },
    {
      id: "material-types",
      label: "Material types",
      navDescription: "PLA, PETG, resin, hardware, packaging.",
      queryKey: ["material-types"],
      list: materialTypesApi.list,
      render: () => (
        <ReferenceDataTable
          title="Material types"
          description="What a material is made of. Renaming one updates every material that uses it."
          segment="material-types"
          queryKey={["material-types"]}
          api={{
            list: materialTypesApi.list,
            create: materialTypesApi.findOrCreate,
            update: materialTypesApi.update,
            remove: materialTypesApi.remove,
            merge: materialTypesApi.merge,
          }}
          fields={[{ key: "name", label: "Name" }]}
          usageLabel={(n) => `${n} material${n === 1 ? "" : "s"}`}
        />
      ),
    },
    {
      id: "material-categories",
      label: "Material categories",
      navDescription: "Carries behaviour: colour, cost per kg, consumed by failed builds, kitting per order.",
      queryKey: ["material-categories"],
      list: materialCategoriesApi.list,
      render: () => (
        <ReferenceDataTable
          title="Material categories"
          description={
            <>
              What kind of thing a material is. Each category's settings change how its materials behave,
              for example whether a failed build uses them up, or whether they're packaging. Order decides how
              the materials list groups and sorts.{" "}
              <HelpLink doc="material-categories">What each setting does</HelpLink>
            </>
          }
          segment="material-categories"
          queryKey={["material-categories"]}
          api={{
            list: materialCategoriesApi.list,
            create: materialCategoriesApi.findOrCreate,
            update: materialCategoriesApi.update,
            remove: materialCategoriesApi.remove,
            merge: materialCategoriesApi.merge,
            reorder: materialCategoriesApi.reorder,
          }}
          fields={[
            { key: "name", label: "Name" },
            {
              key: "default_unit",
              label: "Default unit",
              type: "select",
              placeholder: "Leave unchanged",
              options: units.map((u) => ({ value: u.name, label: u.name })),
            },
            {
              key: "tracks_colour",
              label: "Has a colour",
              type: "checkbox",
              tooltip: "Shows a Colour field on materials in this category, for things that come in several colours.",
            },
            {
              key: "tracks_material_type",
              label: "Has a material type (groups substitutable materials)",
              type: "checkbox",
              tooltip:
                "Shows a Material type field (PLA, soy wax, sterling silver…). Materials in this category with the same type can stand in for each other.",
            },
            {
              key: "cost_per_kg_display",
              label: "Show cost per kg",
              type: "checkbox",
              tooltip: "Shows average cost per kilogram rather than per gram. Display only: stock is still kept in grams.",
            },
            {
              key: "consumed_on_failed_build",
              label: "Consumed by failed builds",
              type: "checkbox",
              tooltip:
                "When a build has failures, these materials are taken out of stock for the failed items too: they're used up even when a make goes wrong.",
            },
            {
              key: "show_in_kitting_bom_list",
              label: "Show in Kitting BOM list",
              type: "checkbox",
              tooltip: "Lets these materials be chosen as packaging in a product's kitting BOM. Turn on for packaging, labels and inserts.",
            },
            // The two below only make sense for a category that is kitting material at all, and
            // the second only for one that is capped to one per order: each needs the one above.
            {
              key: "auto_kitting_per_order",
              label: "Kitting: one per order, not per unit",
              type: "checkbox",
              requires: "show_in_kitting_bom_list",
              tooltip: "Used once per order however many items are in it: one mailer for three candles, not three.",
            },
            {
              key: "kitting_check_duplicates",
              label: "Kitting: check when an order has more than one",
              type: "checkbox",
              requires: "auto_kitting_per_order",
              tooltip:
                "When an order's items use two or more different materials from this category (e.g. two different box sizes), the order must be manually checked before it can ship. Use it for parcel boxes, and keep labels and tape in a category of their own.",
            },
          ]}
          usageLabel={(n) => `${n} material${n === 1 ? "" : "s"}`}
        />
      ),
    },
    {
      id: "material-units",
      label: "Units",
      navDescription: "g, ml, each, metres… and how finely each is counted.",
      queryKey: ["material-units"],
      list: materialUnitsApi.list,
      render: () => (
        <ReferenceDataTable
          title="Units"
          description="The units a material can be measured in. Decimal places is how fine a quantity may be: 0 for things you count (each), 2 for metres, blank for no limit (g, ml). A unit with decimal places shows to exactly that many places. Changing it doesn't touch stock already recorded, only what can be entered from then on. Renaming a unit updates every material that uses it."
          segment="material-units"
          queryKey={["material-units"]}
          api={{
            list: materialUnitsApi.list,
            create: materialUnitsApi.findOrCreate,
            update: materialUnitsApi.update,
            remove: materialUnitsApi.remove,
            reorder: materialUnitsApi.reorder,
          }}
          fields={[
            { key: "name", label: "Name" },
            {
              key: "decimal_places",
              label: "Decimal places",
              type: "number",
              placeholder: "No limit",
              hint: "0 to 4. Leave blank for no limit.",
            },
            { key: "show_suffix", label: "Show the name beside quantities", type: "checkbox" },
          ]}
          usageLabel={(n) => `${n} material${n === 1 ? "" : "s"}`}
        />
      ),
    },
    {
      id: "product-categories",
      label: "Product categories",
      navDescription: "Groups products in the list, in counting and in stock takes.",
      queryKey: ["product-categories"],
      list: productCategoriesApi.list,
      render: () => (
        <ReferenceDataTable
          title="Product categories"
          description="What kind of thing a product is. Groups products for stock-count scheduling and for scoping a stock take. Renaming one updates every product that uses it."
          segment="product-categories"
          queryKey={["product-categories"]}
          api={{
            list: productCategoriesApi.list,
            create: productCategoriesApi.findOrCreate,
            update: productCategoriesApi.update,
            remove: productCategoriesApi.remove,
            merge: productCategoriesApi.merge,
          }}
          fields={[{ key: "name", label: "Name" }]}
          usageLabel={(n) => `${n} product${n === 1 ? "" : "s"}`}
        />
      ),
    },
    {
      id: "colours",
      label: "Colours",
      navDescription: "Promoted from free text so duplicates can be merged.",
      queryKey: ["colours"],
      list: coloursApi.list,
      render: () => (
        <ReferenceDataTable
          title="Colours"
          description="Promoted from free text, so the same colour on several materials is one entry you can rename or merge. Duplicates like 'Black' and 'black' were folded together when this table was created."
          segment="colours"
          queryKey={["colours"]}
          api={{
            list: coloursApi.list,
            create: coloursApi.findOrCreate,
            update: coloursApi.update,
            remove: coloursApi.remove,
            merge: coloursApi.merge,
          }}
          fields={[
            { key: "name", label: "Name" },
            { key: "hex_code", label: "Hex code", placeholder: "#ff00aa" },
          ]}
          usageLabel={(n) => `${n} material${n === 1 ? "" : "s"}`}
          rowLeading={(row) => (
            <span
              className="h-3.5 w-3.5 shrink-0 rounded-full border border-slate-300"
              style={{ backgroundColor: (row as { hex_code?: string }).hex_code ?? "transparent" }}
            />
          )}
        />
      ),
    },
    {
      id: "file-types",
      label: "File types",
      navDescription: "The sections on a product's Assets tab.",
      queryKey: ["file-types"],
      list: fileTypesApi.list,
      render: () => (
        <ReferenceDataTable<FileType>
          title="File types"
          description={
            <>
              The kinds of file a product can hold, each a section on its Assets tab. Turn on Show on every
              product for the ones you nearly always use; add the others product by product.{" "}
              <HelpLink doc="product-files">About product files</HelpLink>
            </>
          }
          segment="file-types"
          queryKey={["file-types"]}
          api={{
            list: fileTypesApi.list,
            create: fileTypesApi.findOrCreate,
            update: fileTypesApi.update,
            remove: fileTypesApi.remove,
          }}
          fields={[
            { key: "name", label: "Name" },
            { key: "on_by_default", label: "Show on every product", type: "checkbox" },
          ]}
          usageLabel={(n) => `${n} file${n === 1 ? "" : "s"}`}
          isBuiltIn={(row) => row.is_images}
        />
      ),
    },
  ];

  const active = lists.find((l) => l.id === activeId)!;

  // Switching lists unmounts the open table, and with it any unsaved edit in an expanded row, so
  // ask first. List ids double as the tables' DirtyPath segments.
  const selectList = (id: ListId) => {
    if (id === activeId) return;
    guard.attempt(() => setActiveId(id), { prefix: `${activeId}/` });
  };

  return (
    <div className="flex items-start gap-4">
      <nav className="flex w-[196px] shrink-0 flex-col gap-0.5 rounded-[9px] border border-slate-200 bg-white p-2">
        {lists.map((list) => (
          <ListNavItem key={list.id} list={list} active={list.id === activeId} onSelect={() => selectList(list.id)} />
        ))}
      </nav>
      {/* Keyed so each list gets fresh state: every list renders the same component type in the
          same spot, so without it the expanded row id carries over to the next list. */}
      <div key={active.id} className="min-w-0 flex-1">
        {active.render()}
      </div>
    </div>
  );
}

function ListNavItem({ list, active, onSelect }: { list: ListDef; active: boolean; onSelect: () => void }) {
  const { data } = useQuery({ queryKey: list.queryKey, queryFn: list.list });
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`flex flex-col items-start gap-0.5 rounded-md px-2.5 py-2 text-left text-sm ${
        active ? "bg-slate-100 font-medium text-slate-900" : "text-slate-600 hover:bg-slate-50"
      }`}
    >
      <span className="flex w-full items-center justify-between gap-2">
        {list.label}
        {data && (
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-500">
            {data.length}
          </span>
        )}
      </span>
      <span className="text-[11.5px] font-normal leading-snug text-slate-500">{list.navDescription}</span>
    </button>
  );
}
