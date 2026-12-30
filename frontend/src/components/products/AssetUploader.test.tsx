import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Asset, ProductFileType } from "../../api/types";
import { fileTypesApi } from "../../api/assets";
import { AssetUploader } from "./AssetUploader";

const type = (id: number, name: string, extra: Partial<ProductFileType> = {}): ProductFileType => ({
  id,
  name,
  is_images: false,
  on_by_default: false,
  usage_count: 0,
  shown: false,
  ...extra,
});

vi.mock("../../api/assets", () => ({
  assetsApi: {
    list: vi.fn(async () => [
      { id: 9, asset_type: "file", file_type_id: 2, original_filename: "build.pdf" } as Asset,
    ]),
  },
  fileTypesApi: {
    forProduct: vi.fn(),
    setShown: vi.fn(async () => []),
    findOrCreate: vi.fn(async (name: string) => ({ id: 4, name })),
  },
}));
// The real hook registers with the router's unsaved-changes guard.
vi.mock("../../hooks/useEditableCopy", async () => {
  const { useState } = await import("react");
  return {
    useEditableCopy: () => {
      const [value, setValue] = useState("");
      return { value, setValue, markSaved: setValue };
    },
  };
});
vi.mock("../help/HelpLink", () => ({ HelpLink: () => null }));

function renderTab() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AssetUploader productId={1} />
    </QueryClientProvider>,
  );
}

describe("AssetUploader", () => {
  beforeEach(() => {
    vi.mocked(fileTypesApi.forProduct).mockResolvedValue([
      type(1, "Images", { is_images: true, shown: true }),
      type(2, "Assembly guides", { shown: true, usage_count: 1 }),
      type(3, "Patterns"),
    ]);
  });

  it("shows the product's sections, each with its own files", async () => {
    renderTab();
    const guides = await screen.findByRole("region", { name: "Assembly guides" });
    await waitFor(() => expect(guides).toHaveTextContent("build.pdf"));
    expect(screen.getByRole("region", { name: "Images" })).not.toHaveTextContent("build.pdf");
    expect(screen.queryByRole("region", { name: "Patterns" })).toBeNull();
  });

  it("only offers to remove a section that is empty", async () => {
    renderTab();
    await screen.findByText("build.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Remove section" }));
    await waitFor(() => expect(fileTypesApi.setShown).toHaveBeenCalledWith(1, 1, false));
  });

  it("adds an existing type, and creates a new one straight onto the product", async () => {
    renderTab();
    fireEvent.click(await screen.findByRole("button", { name: "+ Patterns" }));
    await waitFor(() => expect(fileTypesApi.setShown).toHaveBeenCalledWith(1, 3, true));

    fireEvent.change(screen.getByLabelText("New file type name"), { target: { value: "Recipes " } });
    fireEvent.click(await screen.findByRole("button", { name: "Create and add" }));
    await waitFor(() => expect(fileTypesApi.setShown).toHaveBeenCalledWith(1, 4, true));
    expect(fileTypesApi.findOrCreate).toHaveBeenCalledWith("Recipes");
  });
});
