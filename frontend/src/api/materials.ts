import { api, downloadCsv, materialImageUploadUrl, uploadCsv, type CsvImportResult } from "./client";
import { getSettings, uploadFile } from "../lib/tauri";
import type { ABCClass, Material, MaterialMergePlan, MaterialStockHistoryEntry, MaterialUnit } from "./types";

export interface MaterialInput {
  name: string;
  /** A category name. The backend finds-or-creates it and resolves the id. */
  category: string;
  unit: MaterialUnit;
  reorder_threshold: string;
  colour?: string | null;
  material_type_id?: number | null;
  barcode?: string | null;
  manufacturer_id?: number | null;
  default_supplier_id?: number | null;
  pack_size?: string | null;
  can_split?: boolean;
  product_url?: string | null;
  /** Null means "inherit" for both — the backend resolves through category then the
   * shop-wide default (services/abc.py). */
  abc_class?: ABCClass | null;
  stock_take_interval_days?: number | null;
}

export const materialsApi = {
  list: () => api.get<Material[]>("/materials"),
  get: (id: number) => api.get<Material>(`/materials/${id}`),
  create: (input: MaterialInput) => api.post<Material>("/materials", input),
  update: (id: number, input: Partial<MaterialInput> & { is_active?: boolean }) =>
    api.patch<Material>(`/materials/${id}`, input),
  remove: (id: number) => api.delete<void>(`/materials/${id}`),
  // Read-only: what merging `id` into target would touch.
  previewMerge: (id: number, targetId: number) =>
    api.post<MaterialMergePlan>(`/materials/${id}/merge/preview`, { target_id: targetId }),
  // Repoints every reference, folds the stock/cost histories together, deletes `id`.
  // Returns the target. 409 (plain string) while a blocker stands.
  merge: (id: number, targetId: number) => api.post<Material>(`/materials/${id}/merge`, { target_id: targetId }),
  listColours: () => api.get<string[]>("/materials/colours"),
  listByType: (materialTypeId: number) => api.get<Material[]>(`/materials?material_type_id=${materialTypeId}`),
  getStockHistory: (id: number, limit?: number) =>
    api.get<MaterialStockHistoryEntry[]>(
      `/materials/${id}/stock-history${limit != null ? `?limit=${limit}` : ""}`
    ),
  adjust: (id: number, mode: "adjust" | "set", value: string, reason: string, from_location_id?: number | null) =>
    api.post<Material>(`/materials/${id}/adjustments`, { mode, value, reason, from_location_id: from_location_id ?? null }),
  uploadImage: async (
    materialId: number,
    filePath: string,
    originalFilename: string,
    onProgress?: (loaded: number, total: number) => void
  ): Promise<void> => {
    const { sharedPassword } = await getSettings();
    const url = await materialImageUploadUrl(materialId);
    const params = new URLSearchParams({ original_filename: originalFilename });
    await uploadFile(
      `${url}?${params.toString()}`,
      filePath,
      { Authorization: `Bearer ${sharedPassword ?? ""}`, "Content-Type": "application/octet-stream" },
      onProgress
    );
  },
  removeImage: (materialId: number) => api.delete<void>(`/materials/${materialId}/image`),
  importImageUrl: (materialId: number, url: string) =>
    api.post<Material>(`/materials/${materialId}/image/import-url`, { url }),
  exportCsv: () => downloadCsv("/materials/export", "materials.csv"),
  importCsv: (fileBytes: Uint8Array, filename: string): Promise<CsvImportResult> =>
    uploadCsv("/materials/import", fileBytes, filename),
};
