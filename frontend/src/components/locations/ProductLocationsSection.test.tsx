import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ProductStored, VariantStored } from "../../api/locations";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());
vi.mock("@tanstack/react-router", () => ({
  Link: ({ children, to }: { children: ReactNode; to: string }) => <a href={to}>{children}</a>,
}));

const { setRoutes, calls } = await import("../../test/fakeBackend");
const { ProductLocationsSection } = await import("./ProductLocationsSection");

const location = (id: number, name: string) => ({
  id,
  parent_id: null,
  name,
  code: `LOC-00000${id}`,
  notes: null,
  archived: false,
  own_items: 0,
  rolled_up_items: 0,
  needs_attention: false,
});

const TREE = {
  locations: [location(1, "Shelf"), location(2, "Loft")],
  total_locations: 2,
  attention_locations: 0,
  empty_locations: 0,
  unplaced_items: 0,
  placeable_items: 3,
};

const variant = (id: number, name: string, at: string | null, followsDefault: boolean, unassigned = "0"): VariantStored => ({
  variant_id: id,
  variant_name: name,
  follows_default: followsDefault,
  stored: {
    name: `Coaster — ${name}`,
    unit: "each",
    total: "4",
    placed: at ? "4" : "0",
    unassigned,
    drift: "0",
    follows_stock: Boolean(at),
    placements: at ? [{ id, location_id: at === "Shelf" ? 1 : 2, location_path: [at], qty: "4", is_primary: true }] : [],
  },
});

function serve(stored: ProductStored) {
  setRoutes([
    { method: "GET", path: "/placements/product/1", respond: () => stored },
    { method: "GET", path: "/locations", respond: () => TREE },
    { method: "POST", path: "/placements/product/1/keep", respond: () => undefined },
  ]);
}

function renderTab() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ProductLocationsSection productId={1} productName="Coaster" hasVariants />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  setRoutes([]);
  calls.length = 0;
});

const WITH_DEFAULT: ProductStored = {
  default_location_id: 1,
  default_path: ["Shelf"],
  variants: [
    variant(1, "Red", "Shelf", true),
    variant(2, "Blue", "Loft", false),
    variant(3, "Green", "Shelf", true, "3"),
  ],
};

describe("ProductLocationsSection", () => {
  it("lists only the variants that differ or need attention", async () => {
    serve(WITH_DEFAULT);
    renderTab();
    expect(await screen.findByRole("button", { name: "Edit Blue" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit Green" })).toBeInTheDocument();
    expect(screen.getByText(/not put away/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit Red" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Show 1 kept at the default" }));
    expect(screen.getByRole("button", { name: "Edit Red" })).toBeInTheDocument();
  });

  it("returns a variant to the default", async () => {
    serve(WITH_DEFAULT);
    renderTab();
    fireEvent.click(await screen.findByRole("button", { name: "Use default for Blue" }));
    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "POST",
          path: "/placements/product/1/keep",
          body: { variant_ids: [2], location_id: null },
        }),
      ),
    );
  });

  it("does not flag unplaced variants on a product with no default", async () => {
    serve({ default_location_id: null, default_path: null, variants: [variant(1, "Red", null, false, "4")] });
    renderTab();
    expect(await screen.findByText("No variants have a location yet.")).toBeInTheDocument();
    expect(screen.queryByText("Needs attention")).not.toBeInTheDocument();
  });
});
