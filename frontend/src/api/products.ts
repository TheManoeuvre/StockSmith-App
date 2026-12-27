import type { Personalisation } from "./types";
import { api, downloadCsv, uploadCsv, type CsvImportResult } from "./client";
import type {
  ListingPlatform,
  ABCClass,
  AttributeValueMergePlan,
  AttributeValueMergePreviewRequest,
  AttributeValueMergeRequest,
  AttributeValueMergeResult,
  AttributeValueRenameRequest,
  AttributeValueRenameResult,
  BomLine,
  BomLineRead,
  Build,
  BulkBomAmendRequest,
  BulkBomAmendResult,
  BundleItem,
  BundleItemRead,
  KittingBomLine,
  KittingBomLineRead,
  PricingMode,
  Product,
  ProductPage,
  ProductPriceSnapshot,
  ProductStockEvent,
  PlatformConflictResolution,
  SharedMaterialResolution,
  StockAdjustment,
  Variant,
  VariantAttributeSpec,
} from "./types";

export interface ProductInput {
  name: string;
  sku?: string | null;
  description?: string | null;
  barcode?: string | null;
  is_bundle?: boolean;
  sale_price?: string | null;
  shipping_profile_id?: number | null;
  platform_fee_percent?: string | null;
  platform_ceiling_qty?: number | null;
  push_buildable_capacity?: boolean;
  personalisation?: Personalisation;
  pricing_mode?: PricingMode;
  pricing_variable_attribute?: number | null;
  product_category_id?: number | null;
  /** Null means "inherit" for both — the backend resolves through the product category then the
   * shop-wide default (services/abc.py). */
  abc_class?: ABCClass | null;
  stock_take_interval_days?: number | null;
  /** Rename only — slots are positional and one holding values cannot be cleared (400). */
  variant_attribute1_name?: string | null;
  variant_attribute2_name?: string | null;
  variant_attribute3_name?: string | null;
}

// Several pickers (bundle items, manual order lines, unmapped-SKU mapping) need the
// whole catalog as a flat dropdown, not one page of it — `list()` below requests it in
// a single call via a generously large limit rather than a separate unpaginated
// endpoint. Matches the `le` bound on the backend's `GET /products` limit param.
const ALL_PRODUCTS_LIMIT = 10000;

export const productsApi = {
  list: () => api.get<ProductPage>(`/products?limit=${ALL_PRODUCTS_LIMIT}&offset=0`).then((page) => page.items),
  listPaged: (
    limit: number,
    offset: number,
    opts: { cogsIncomplete?: boolean; includeInactive?: boolean; soldOn?: ListingPlatform; q?: string } = {},
  ) =>
    api.get<ProductPage>(
      // Filtered server-side: the list is paginated, so narrowing it client-side would
      // filter only the current page and leave the total wrong.
      `/products?limit=${limit}&offset=${offset}` +
        `${opts.cogsIncomplete ? "&cogs_incomplete=true" : ""}` +
        `${opts.includeInactive ? "&include_inactive=true" : ""}` +
        `${opts.soldOn ? `&sold_on=${opts.soldOn}` : ""}` +
        `${opts.q?.trim() ? `&q=${encodeURIComponent(opts.q.trim())}` : ""}`,
    ),
  get: (id: number) => api.get<Product>(`/products/${id}`),
  create: (input: ProductInput) => api.post<Product>("/products", input),
  update: (id: number, input: Partial<ProductInput> & { is_active?: boolean }) =>
    api.patch<Product>(`/products/${id}`, input),
  remove: (id: number) => api.delete<void>(`/products/${id}`),
  getBom: (id: number) => api.get<BomLineRead[]>(`/products/${id}/bom`),
  replaceBom: (id: number, lines: BomLine[]) => api.put<BomLineRead[]>(`/products/${id}/bom`, lines),
  getKittingBom: (id: number) => api.get<KittingBomLineRead[]>(`/products/${id}/kitting-bom`),
  replaceKittingBom: (id: number, lines: KittingBomLine[]) =>
    api.put<KittingBomLineRead[]>(`/products/${id}/kitting-bom`, lines),
  listVariants: (id: number) => api.get<Variant[]>(`/products/${id}/variants`),
  createVariant: (
    id: number,
    input: { variant_name: string; sku_suffix?: string | null; on_platform_conflict?: PlatformConflictResolution }
  ) => api.post<Variant>(`/products/${id}/variants`, input),
  generateVariants: (
    id: number,
    attributes: VariantAttributeSpec[],
    onSharedMaterial: SharedMaterialResolution = "ask",
    onPlatformConflict: PlatformConflictResolution = "ask"
  ) =>
    api.post<Variant[]>(`/products/${id}/variants/generate`, {
      attributes,
      on_shared_material: onSharedMaterial,
      on_platform_conflict: onPlatformConflict,
    }),
  // Defaults to a preview server-side — pass apply: true only after the user has seen it.
  amendVariantBomOverrides: (id: number, payload: BulkBomAmendRequest) =>
    api.post<BulkBomAmendResult>(`/products/${id}/variants/bom-overrides/amend`, payload),
  // 409 (plain-string detail) when new_value already exists in that slot — offer a merge.
  renameAttributeValue: (id: number, payload: AttributeValueRenameRequest) =>
    api.post<AttributeValueRenameResult>(`/products/${id}/attribute-values/rename`, payload),
  previewAttributeValueMerge: (id: number, payload: AttributeValueMergePreviewRequest) =>
    api.post<AttributeValueMergePlan>(`/products/${id}/attribute-values/merge/preview`, payload),
  // 409 with code "live_listing_conflicts" until on_live_listing is "proceed".
  mergeAttributeValue: (id: number, payload: AttributeValueMergeRequest) =>
    api.post<AttributeValueMergeResult>(`/products/${id}/attribute-values/merge`, payload),
  listBuilds: (id: number) => api.get<Build[]>(`/products/${id}/builds`),
  listStockAdjustments: (id: number) => api.get<StockAdjustment[]>(`/products/${id}/stock-adjustments`),
  listStockHistory: (id: number) => api.get<ProductStockEvent[]>(`/products/${id}/stock-history`),
  getBundleItems: (id: number) => api.get<BundleItemRead[]>(`/products/${id}/bundle-items`),
  replaceBundleItems: (id: number, items: BundleItem[]) =>
    api.put<BundleItemRead[]>(`/products/${id}/bundle-items`, items),
  getPriceHistory: (id: number) => api.get<ProductPriceSnapshot[]>(`/products/${id}/price-history`),
  exportCsv: () => downloadCsv("/products/export", "products.csv"),
  importCsv: (fileBytes: Uint8Array, filename: string): Promise<CsvImportResult> =>
    uploadCsv("/products/import", fileBytes, filename),
  exportVariantsCsv: () => downloadCsv("/products/variants/export", "variants.csv"),
  importVariantsCsv: (fileBytes: Uint8Array, filename: string): Promise<CsvImportResult> =>
    uploadCsv("/products/variants/import", fileBytes, filename),
  exportBomsCsv: () => downloadCsv("/products/boms/export", "boms.csv"),
  importBomsCsv: (fileBytes: Uint8Array, filename: string): Promise<CsvImportResult> =>
    uploadCsv("/products/boms/import", fileBytes, filename),
};

export const buildsApi = {
  create: (input: {
    product_id: number;
    variant_id?: number | null;
    /** Build for this order line instead of for stock. */
    order_line_id?: number | null;
    qty_built: number;
    qty_failed?: number;
    failed_consumption?: Record<number, boolean> | null;
    /** material_id -> units' worth of that material scrapped (qty_required x units leaves
     *  stock). Omitted materials default to qty_failed. May be fractional. */
    failed_units?: Record<number, number> | null;
    /** material_id -> substitute_material_id: BOM lines to draw from a curated fallback
     *  instead. Only ever sent after the person has confirmed the swap. */
    substitutions?: Record<number, number> | null;
    notes?: string | null;
  }) => api.post<Build>("/builds", input),
};

export const stockAdjustmentsApi = {
  create: (input: {
    product_id: number;
    variant_id?: number | null;
    mode: "adjust" | "set";
    value: number;
    reason: string;
    /** Where a decrease comes from when the item is kept in several places. */
    from_location_id?: number | null;
  }) => api.post<StockAdjustment>("/stock-adjustments", input),
};
