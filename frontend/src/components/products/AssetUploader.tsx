import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { assetsApi, fileTypesApi } from "../../api/assets";
import { assetDownloadUrl, platformFetch } from "../../api/client";
import { pickFile } from "../../lib/tauri";
import { useAssetUrl } from "../../hooks/useAssetUrl";
import { useLazyVisible } from "../../hooks/useLazyVisible";
import type { Asset, ProductFileType } from "../../api/types";
import { ErrorBanner } from "../common/ErrorBanner";
import { HelpLink } from "../help/HelpLink";
import { useEditableCopy } from "../../hooks/useEditableCopy";

/** Fetches an asset's original bytes with auth and hands the viewer a save dialog — works
 *  in the Tauri webview where a plain <a href> to a Bearer-guarded URL can't. */
function DownloadButton({
  assetId,
  filename,
  className,
}: {
  assetId: number;
  filename: string;
  className?: string;
}) {
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    try {
      const { url, headers } = await assetDownloadUrl(assetId);
      const res = await platformFetch(url, { headers });
      if (!res.ok) return;
      const objectUrl = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(objectUrl);
    } finally {
      setBusy(false);
    }
  };
  return (
    <button
      type="button"
      onClick={download}
      disabled={busy}
      className={className ?? "text-xs text-slate-600 underline disabled:opacity-50"}
    >
      {busy ? "…" : "Download"}
    </button>
  );
}

export function AssetUploader({ productId }: { productId: number }) {
  const queryClient = useQueryClient();
  const assetsKey = ["products", productId, "assets"];
  const typesKey = ["products", productId, "file-types"];
  const { data: assets } = useQuery({ queryKey: assetsKey, queryFn: () => assetsApi.list(productId) });
  const { data: fileTypes } = useQuery({ queryKey: typesKey, queryFn: () => fileTypesApi.forProduct(productId) });

  // File counts ride on the types, so any change to the files refreshes both.
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: assetsKey });
    queryClient.invalidateQueries({ queryKey: typesKey });
    queryClient.invalidateQueries({ queryKey: ["file-types"] });
  };

  const uploadMutation = useMutation({
    mutationFn: async (type: ProductFileType) => {
      const picked = await pickFile();
      if (!picked) return;
      await assetsApi.upload(
        productId,
        picked.path,
        picked.name,
        type.is_images ? "listing_image" : "file",
        undefined,
        undefined,
        type.is_images ? undefined : type.id,
      );
    },
    onSuccess: invalidate,
  });

  const importUrlMutation = useMutation({
    mutationFn: (url: string) => assetsApi.importUrl(productId, url, "listing_image"),
    onSuccess: invalidate,
  });

  const removeMutation = useMutation({
    mutationFn: (assetId: number) => assetsApi.remove(assetId),
    onSuccess: invalidate,
  });

  const shownMutation = useMutation({
    mutationFn: ({ typeId, shown }: { typeId: number; shown: boolean }) =>
      fileTypesApi.setShown(productId, typeId, shown),
    onSuccess: invalidate,
  });

  // Creating from here adds the type to this product in the same step.
  const createMutation = useMutation({
    mutationFn: async (name: string) => {
      const type = await fileTypesApi.findOrCreate(name);
      await fileTypesApi.setShown(productId, type.id, true);
    },
    onSuccess: invalidate,
  });

  const filesOf = (type: ProductFileType) =>
    assets?.filter((a) =>
      type.is_images ? a.asset_type === "listing_image" : a.file_type_id === type.id,
    ) ?? [];

  return (
    <div className="flex flex-col gap-4">
      <h3 className="text-md font-semibold">
        Assets · {assets?.length ?? 0} {(assets?.length ?? 0) === 1 ? "file" : "files"}
      </h3>
      <ErrorBanner
        error={
          uploadMutation.error ??
          removeMutation.error ??
          importUrlMutation.error ??
          shownMutation.error ??
          createMutation.error
        }
      />
      {fileTypes
        ?.filter((type) => type.shown)
        .map((type) => (
          <AssetSection
            key={type.id}
            type={type}
            assets={filesOf(type)}
            onUpload={() => uploadMutation.mutate(type)}
            onImportUrl={(url) => importUrlMutation.mutate(url)}
            onRemove={(assetId) => removeMutation.mutate(assetId)}
            onHide={() => shownMutation.mutate({ typeId: type.id, shown: false })}
          />
        ))}
      {fileTypes && (
        <AddFileType
          available={fileTypes.filter((type) => !type.shown)}
          busy={shownMutation.isPending || createMutation.isPending}
          onAdd={(typeId) => shownMutation.mutate({ typeId, shown: true })}
          onCreate={(name) => createMutation.mutateAsync(name)}
        />
      )}
    </div>
  );
}

function AddFileType({
  available,
  busy,
  onAdd,
  onCreate,
}: {
  available: ProductFileType[];
  busy: boolean;
  onAdd: (typeId: number) => void;
  onCreate: (name: string) => Promise<unknown>;
}) {
  const { value: name, setValue: setName, markSaved } = useEditableCopy<string>({
    key: "assets/new-file-type",
    label: "New file type",
    initial: "",
    seed: "",
    seedKey: "const",
  });

  return (
    <div className="flex flex-col gap-2 rounded border border-dashed border-slate-300 p-3">
      <h3 className="font-medium">Add a file type</h3>
      <p className="text-xs text-slate-500">
        Adds a section to this product, for patterns, recipes, 3MF files or anything else.{" "}
        <HelpLink doc="product-files">About file types</HelpLink>
      </p>
      {available.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {available.map((type) => (
            <button
              key={type.id}
              type="button"
              disabled={busy}
              onClick={() => onAdd(type.id)}
              className="rounded border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-50"
            >
              + {type.name}
            </button>
          ))}
        </div>
      )}
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!name.trim()) return;
          // Kept on failure, so it can be corrected; the error shows above.
          onCreate(name.trim()).then(
            () => markSaved(""),
            () => {},
          );
        }}
      >
        <input
          aria-label="New file type name"
          maxLength={60}
          className="flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
          placeholder="New file type, e.g. Patterns"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <button
          type="submit"
          disabled={!name.trim() || busy}
          className="rounded border border-slate-300 px-3 py-1 text-sm disabled:cursor-not-allowed disabled:opacity-50"
        >
          Create and add
        </button>
      </form>
    </div>
  );
}

function ImageUrlImport({ onImportUrl }: { onImportUrl: (url: string) => void }) {
  // A submit-and-clear command form, so it diffs against "" rather than server data — enough
  // to warn about a pasted-but-not-imported URL on navigate-away.
  const { value: url, setValue: setUrl, markSaved: markImported } = useEditableCopy<string>({
    key: "assets/images",
    label: "Image URL",
    initial: "",
    seed: "",
    seedKey: "const",
  });

  return (
    <form
      className="mb-2 flex gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (url.trim()) {
          onImportUrl(url.trim());
          markImported("");
        }
      }}
    >
      <input
        className="flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
        placeholder="Paste image URL, or drag a link here…"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
      />
      <button
        type="submit"
        disabled={!url.trim()}
        className="rounded border border-slate-300 px-3 py-1 text-sm disabled:cursor-not-allowed disabled:opacity-50"
      >
        Import
      </button>
    </form>
  );
}

function AssetSection({
  type,
  assets,
  onUpload,
  onImportUrl,
  onRemove,
  onHide,
}: {
  type: ProductFileType;
  assets: Asset[];
  onUpload: () => void;
  onImportUrl: (url: string) => void;
  onRemove: (assetId: number) => void;
  onHide: () => void;
}) {
  const [isDragOver, setIsDragOver] = useState(false);

  return (
    <section
      aria-label={type.name}
      className={`rounded bg-white p-3 shadow-sm ${isDragOver ? "ring-2 ring-slate-400" : ""}`}
      onDragOver={(e) => {
        if (type.is_images && e.dataTransfer.types.includes("text/uri-list")) {
          e.preventDefault();
          setIsDragOver(true);
        }
      }}
      onDragLeave={() => setIsDragOver(false)}
      onDrop={(e) => {
        if (!type.is_images) return;
        const droppedUrl = e.dataTransfer.getData("text/uri-list") || e.dataTransfer.getData("text/plain");
        if (droppedUrl) {
          e.preventDefault();
          onImportUrl(droppedUrl);
        }
        setIsDragOver(false);
      }}
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="min-w-0 truncate font-medium">{type.name}</h3>
        <div className="flex shrink-0 items-center gap-3">
          {assets.length === 0 && (
            <button type="button" onClick={onHide} className="text-xs text-slate-500 underline">
              Remove section
            </button>
          )}
          <button type="button" onClick={onUpload} className="rounded border border-slate-300 px-3 py-1 text-sm">
            Upload
          </button>
        </div>
      </div>
      {type.is_images && <ImageUrlImport onImportUrl={onImportUrl} />}
      {type.is_images ? (
        <div className="flex flex-wrap gap-3">
          {assets.map((asset) => (
            <AssetThumb
              key={asset.id}
              assetId={asset.id}
              filename={asset.original_filename}
              dimensions={asset.width_px && asset.height_px ? `${asset.width_px}×${asset.height_px}` : null}
              isImage
              onRemove={() => onRemove(asset.id)}
            />
          ))}
        </div>
      ) : (
        assets.length > 0 && (
          <ul className="divide-y divide-slate-100 text-sm">
            {assets.map((asset) => (
              <li key={asset.id} className="flex items-center gap-3 py-1.5">
                <span className="min-w-0 flex-1 truncate">{asset.original_filename}</span>
                <span className="shrink-0 text-xs tabular-nums text-slate-400">
                  {asset.width_px && asset.height_px ? `${asset.width_px}×${asset.height_px}` : "-"}
                </span>
                <DownloadButton assetId={asset.id} filename={asset.original_filename} />
                <button type="button" onClick={() => onRemove(asset.id)} className="shrink-0 text-xs text-red-600">
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )
      )}
    </section>
  );
}

function AssetThumb({
  assetId,
  filename,
  dimensions,
  isImage,
  onRemove,
}: {
  assetId: number;
  filename: string;
  dimensions: string | null;
  isImage: boolean;
  onRemove: () => void;
}) {
  const [wantsPreview, setWantsPreview] = useState(isImage);
  const ref = useRef<HTMLDivElement>(null);
  const isVisible = useLazyVisible(ref);
  const blobUrl = useAssetUrl(wantsPreview && isVisible ? assetId : null);

  return (
    <div ref={ref} className="relative w-24 rounded border border-slate-200 p-1 text-center">
      {isImage && blobUrl ? (
        <img src={blobUrl} alt={filename} className="h-20 w-full object-cover" />
      ) : (
        <div
          className="flex h-20 w-full items-center justify-center bg-slate-100 text-xs"
          onClick={() => setWantsPreview(true)}
        >
          {filename}
        </div>
      )}
      <p className="truncate text-xs">{filename}</p>
      {dimensions && (
        <p className="text-[10px] tabular-nums text-slate-400">{dimensions}</p>
      )}
      <div className="flex items-center justify-center gap-2">
        <DownloadButton assetId={assetId} filename={filename} />
        <button onClick={onRemove} className="text-xs text-red-600">
          Remove
        </button>
      </div>
    </div>
  );
}
