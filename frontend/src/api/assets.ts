import { api, assetUploadUrl } from "./client";
import { getSettings, uploadFile } from "../lib/tauri";
import type { Asset, AssetType, FileType, ProductFileType } from "./types";

export const assetsApi = {
  list: (productId: number) => api.get<Asset[]>(`/products/${productId}/assets`),
  update: (assetId: number, display_order: number) =>
    api.patch<Asset>(`/assets/${assetId}`, { display_order }),
  remove: (assetId: number) => api.delete<void>(`/assets/${assetId}`),
  upload: async (
    productId: number,
    filePath: string,
    originalFilename: string,
    assetType: AssetType,
    variantId?: number,
    onProgress?: (loaded: number, total: number) => void,
    fileTypeId?: number
  ): Promise<void> => {
    const { sharedPassword } = await getSettings();
    const url = await assetUploadUrl(productId);
    const params = new URLSearchParams({ asset_type: assetType, original_filename: originalFilename });
    if (variantId !== undefined) params.set("variant_id", String(variantId));
    if (fileTypeId !== undefined) params.set("file_type_id", String(fileTypeId));
    await uploadFile(
      `${url}?${params.toString()}`,
      filePath,
      {
        Authorization: `Bearer ${sharedPassword ?? ""}`,
        "Content-Type": "application/octet-stream",
      },
      onProgress
    );
  },
  importUrl: (productId: number, url: string, assetType: AssetType, variantId?: number) =>
    api.post<Asset>(
      `/products/${productId}/assets/import-url?${new URLSearchParams({
        asset_type: assetType,
        ...(variantId !== undefined ? { variant_id: String(variantId) } : {}),
      })}`,
      { url }
    ),
};

export const fileTypesApi = {
  list: () => api.get<FileType[]>("/file-types"),
  findOrCreate: (name: string) => api.post<FileType>("/file-types/find-or-create", { name }),
  update: (id: number, input: Record<string, unknown>) => api.patch<FileType>(`/file-types/${id}`, input),
  remove: (id: number) => api.delete<void>(`/file-types/${id}`),
  forProduct: (productId: number) => api.get<ProductFileType[]>(`/products/${productId}/file-types`),
  setShown: (productId: number, fileTypeId: number, shown: boolean) =>
    api.put<ProductFileType[]>(`/products/${productId}/file-types/${fileTypeId}`, { shown }),
};
