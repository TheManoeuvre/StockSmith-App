import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  RouterProvider,
  createMemoryHistory,
  createRouter,
} from "@tanstack/react-router";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

vi.mock("../../api/client", async () =>
  (await import("../../test/fakeBackend")).clientMock(),
);
vi.mock("../../lib/tauri", () => ({
  getSettings: () =>
    Promise.resolve({ backendUrl: "http://127.0.0.1:8000", sharedPassword: "x" }),
  backendHostname: () => Promise.resolve("127.0.0.1"),
}));

const { setRoutes, calls } = await import("../../test/fakeBackend");
const { routeTree } = await import("../../routeTree.gen");

function order(over: Record<string, unknown> = {}) {
  return {
    id: 42,
    platform: null,
    external_order_id: null,
    status: "pending",
    buyer_name: "M. Keyes",
    buyer_note: null,
    order_placed_at: "2026-08-20T09:14:00Z",
    shipped_at: null,
    ship_by_date: null,
    cancelled_at: null,
    notes: null,
    created_at: "2026-08-20T09:14:00Z",
    updated_at: "2026-08-20T09:14:00Z",
    grand_total: "9.99",
    subtotal: "9.99",
    shipping_charged: null,
    shipping_profile_id: null,
    shipping_profile_name: null,
    shipping_cost_snapshot: null,
    tax_charged: null,
    vat_charged: null,
    discount_amount: null,
    refunded_amount: null,
    currency: "GBP",
    payment_fees: null,
    payment_net: null,
    payment_status: "paid",
    financials_synced_at: null,
    materials_cogs: null,
    kitting_cogs: null,
    net_profit: null,
    cogs_pending: false,
    postage_cost_missing: false,
    postage_cost_actual: null,
    postage_cost_effective: null,
    replacement_postage: null,
    replacement_cogs: null,
    replacement_parcels_need_review: false,
    postage_charges: [],
    replacement_parcels: [],
    sync_issue: null,
    pending_marketplace_cancellation: false,
    tracking_number: null,
    carrier: null,
    lines: [],
    ...over,
  };
}

const PROFILES = [
  {
    id: 4,
    name: "Small Parcel 48",
    is_archived: false,
    usage_count: 0,
    price: "3.60",
    price_etsy: null,
    price_ebay: null,
    cost_etsy: "3.65",
    cost_ebay: "3.65",
    cost_manual: "3.65",
    etsy_shipping_profile_id: null,
    ebay_fulfillment_policy_id: null,
    created_at: "",
    updated_at: "",
  },
];

let extraRoutes: { method: "GET" | "POST"; path: string | RegExp; respond: (body?: unknown) => unknown }[] = [];

function routes(o: Record<string, unknown>) {
  return [
    ...extraRoutes,
    { method: "GET" as const, path: "/system/status", respond: () => ({ status: "ok" }) },
    { method: "GET" as const, path: "/orders/42", respond: () => order(o) },
    {
      method: "PATCH" as const,
      path: "/orders/42",
      respond: (body: unknown) => order({ ...o, ...(body as object) }),
    },
    { method: "GET" as const, path: "/shipping-profiles", respond: () => PROFILES },
    {
      method: "GET" as const,
      path: "/orders/42/kitting-overrides",
      respond: () => ({
        overrides: [],
        lines: [],
        effective_cost_total: "0.00",
        consumed_cost_total: "0.00",
      }),
    },
    { method: "GET" as const, path: /^\/orders\?/, respond: () => ({ items: [], total: 0 }) },
    { method: "GET" as const, path: /.*/, respond: () => [] },
  ];
}

async function renderOrder(over: Record<string, unknown> = {}) {
  setRoutes(routes(over));
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: ["/orders/42"] }),
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router as never} />
    </QueryClientProvider>,
  );
  await screen.findByText("M. Keyes", undefined, { timeout: 5000 });
  return router;
}

beforeEach(() => {
  setRoutes([]);
  extraRoutes = [];
});

it("renders the four tabs in the body under the stat tiles", async () => {
  await renderOrder();
  for (const name of ["Fulfilment", "Financials", "Shipping", "Timeline"]) {
    expect(await screen.findByRole("button", { name })).toBeInTheDocument();
  }
  expect(screen.getByText("Order value")).toBeInTheDocument();
});

it("commits a shipping-profile edit through the one footer Save", async () => {
  const user = userEvent.setup();
  await renderOrder();

  await user.click(await screen.findByRole("button", { name: "Shipping" }));
  const select = await screen.findByRole("combobox");
  await user.selectOptions(select, "4");

  const save = screen.getByRole("button", { name: "Save" });
  await waitFor(() => expect(save).toBeEnabled());
  await user.click(save);

  await waitFor(() =>
    expect(
      calls.some(
        (c) =>
          c.method === "PATCH" &&
          c.path === "/orders/42" &&
          (c.body as { shipping_profile_id?: number }).shipping_profile_id === 4,
      ),
    ).toBe(true),
  );
});

it("the footer Revert drops a shipping edit with no PATCH", async () => {
  const user = userEvent.setup();
  await renderOrder();

  await user.click(await screen.findByRole("button", { name: "Shipping" }));
  await user.selectOptions(await screen.findByRole("combobox"), "4");

  await user.click(screen.getByRole("button", { name: "Revert" }));

  await waitFor(() => expect(screen.getByText("No changes")).toBeInTheDocument());
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
});

it("synthesises a timeline from the order's timestamps", async () => {
  const user = userEvent.setup();
  await renderOrder({ status: "shipped", shipped_at: "2026-08-21T10:00:00Z" });

  await user.click(await screen.findByRole("button", { name: "Timeline" }));

  expect(await screen.findByText("Order placed")).toBeInTheDocument();
  expect(screen.getByText(/Marked shipped/)).toBeInTheDocument();
});

it("says where to pick a line from once locations exist, while units are still to ship", async () => {
  const loc = { id: 1, parent_id: null, name: "Shelf", code: "LOC-000001", notes: null, archived: false, own_items: 1, rolled_up_items: 1, needs_attention: false };
  extraRoutes = [
    {
      method: "GET",
      path: "/locations",
      respond: () => ({ locations: [loc], total_locations: 1, attention_locations: 0, empty_locations: 0, unplaced_items: 0, placeable_items: 1 }),
    },
    {
      method: "GET",
      path: "/placements/summary",
      respond: () => [
        { material_id: null, product_id: 9, variant_id: null, name: "Candle", sku: null, unit: "each", primary_path: ["Workshop", "Shelf"], extra_places: 1, placed: "5", total: "5", drift: "0" },
      ],
    },
  ];
  await renderOrder({
    lines: [
      {
        id: 1, order_id: 42, product_id: 9, variant_id: null, product_name: "Candle", variant_name: null, sku: null,
        ordered_qty: 2, allocated_qty: 0, shipped_qty: 0, short_shipped_qty: 0, unit_price: "5.00", currency: "GBP",
        external_line_id: null, needs_mapping: false, cost_per_unit_snapshot: null, variation_text: null,
        substituted_from: null, substituted_to: [],
      },
    ],
  });
  expect(await screen.findByText(/Pick from Workshop › Shelf \(\+1 more place\)/)).toBeInTheDocument();
});

it("substitutes a line for a different product: picks the product, then its variation, and posts both", async () => {
  const user = userEvent.setup();
  extraRoutes = [
    { method: "GET", path: "/products/9/variants", respond: () => [{ id: 90, product_id: 9, variant_name: "Slate", is_active: true }] },
    { method: "GET", path: /^\/products\?/, respond: () => ({ items: [
      { id: 9, name: "Slate Coaster", product_category_name: null },
      { id: 12, name: "Ceramic Coaster", product_category_name: null },
    ], total: 2 }) },
    { method: "GET", path: "/products/12/variants", respond: () => [{ id: 120, product_id: 12, variant_name: "White", is_active: true }] },
    { method: "POST", path: "/orders/lines/1/substitute", respond: () => order() },
  ] as typeof extraRoutes;
  await renderOrder({
    lines: [
      {
        id: 1, order_id: 42, product_id: 9, variant_id: 90, product_name: "Slate Coaster", variant_name: "Slate", sku: null,
        ordered_qty: 4, allocated_qty: 0, shipped_qty: 0, short_shipped_qty: 0, unit_price: "5.00", currency: "GBP",
        external_line_id: null, needs_mapping: false, cost_per_unit_snapshot: null, variation_text: null,
        substituted_from: null, substituted_to: [],
      },
    ],
  });

  await user.click(await screen.findByRole("button", { name: "Substitute" }));
  await user.click(await screen.findByRole("button", { name: /swap for a different product/i }));
  await screen.findByText("Choose a product…");
  await user.selectOptions(screen.getAllByRole("combobox")[0], "12");
  await user.selectOptions(await screen.findByDisplayValue("Choose a variation…"), "120");

  const submit = (() => { const b = screen.getAllByRole("button", { name: "Substitute" }); return b[b.length - 1]; })();
  await waitFor(() => expect(submit).toBeEnabled());
  await user.click(submit);

  await waitFor(() =>
    expect(
      calls.some(
        (c) =>
          c.method === "POST" &&
          c.path === "/orders/lines/1/substitute" &&
          (c.body as { variant_id?: number; qty?: number }).variant_id === 120 &&
          (c.body as { qty?: number }).qty === 4,
      ),
    ).toBe(true),
  );
});

const SHORT_LINE = {
  id: 7, order_id: 42, product_id: 9, variant_id: null, product_name: "Candle", variant_name: null, sku: null,
  ordered_qty: 3, allocated_qty: 0, shipped_qty: 0, short_shipped_qty: 0, unit_price: "5.00", currency: "GBP",
  external_line_id: null, needs_mapping: false, cost_per_unit_snapshot: null, variation_text: null,
  substituted_from: null, substituted_to: [],
};

it("offers Build and allocate on a short line, pre-filled with the shortfall less free stock", async () => {
  const user = userEvent.setup();
  extraRoutes = [
    {
      method: "GET",
      path: "/orders/lines/7/build-preview",
      respond: () => ({ shortfall: 3, free_stock: 1, suggested_qty: 2, can_build: true, reason: null }),
    },
    { method: "POST", path: "/orders/lines/7/build-and-allocate", respond: () => order() },
  ];
  await renderOrder({
    sync_issue: "Etsy shows this order as shipped, but no units are allocated locally: check stock and allocate manually.",
    lines: [SHORT_LINE],
  });

  await user.click(await screen.findByRole("button", { name: "Build and allocate" }));
  const qty = await screen.findByLabelText("Qty to build");
  await waitFor(() => expect(qty).toHaveValue(2));

  await user.click(within(screen.getByRole("dialog", { name: "Build and allocate" })).getByRole("button", { name: "Build and allocate" }));
  await waitFor(() =>
    expect(
      calls.some(
        (c) =>
          c.method === "POST" &&
          c.path === "/orders/lines/7/build-and-allocate" &&
          (c.body as { qty_built: number }).qty_built === 2,
      ),
    ).toBe(true),
  );
});

it("blocks building when the product has no recipe", async () => {
  const user = userEvent.setup();
  extraRoutes = [
    {
      method: "GET",
      path: "/orders/lines/7/build-preview",
      respond: () => ({ shortfall: 3, free_stock: 0, suggested_qty: 3, can_build: false, reason: "This product has no recipe (BOM), so there is nothing to build from" }),
    },
  ];
  await renderOrder({ lines: [SHORT_LINE] });

  await user.click(await screen.findByRole("button", { name: "Build and allocate" }));
  expect(await screen.findByText(/no recipe/)).toBeInTheDocument();
  await waitFor(() =>
    expect(within(screen.getByRole("dialog", { name: "Build and allocate" })).getByRole("button", { name: "Build and allocate" })).toBeDisabled(),
  );
});

it("hides Build and allocate on a fully allocated line", async () => {
  await renderOrder({ lines: [{ ...SHORT_LINE, allocated_qty: 3 }] });
  await screen.findByText("Candle");
  expect(screen.queryByRole("button", { name: "Build and allocate" })).not.toBeInTheDocument();
});
