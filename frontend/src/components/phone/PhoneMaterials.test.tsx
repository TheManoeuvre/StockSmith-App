import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());
vi.mock("../../hooks/useDevice", () => ({ useDevice: () => ({ kind: "phone", wide: false }) }));

const { setRoutes } = await import("../../test/fakeBackend");
const { routeTree } = await import("../../routeTree.gen");

function material(id: number, name: string, extra: object = {}) {
  return {
    id,
    name,
    category: "filament",
    unit: "g",
    current_qty: "100",
    reorder_threshold: "500",
    is_active: true,
    on_order_qty: "0",
    weeks_of_supply: null,
    weeks_of_supply_on_hand: null,
    consumption_rate_per_week: null,
    stockout_status: "insufficient_data",
    lead_time_days: 5,
    default_supplier_id: 7,
    default_supplier_name: "Acme",
    product_url: null,
    pack_size: null,
    image_path: null,
    ...extra,
  };
}

it("groups what to reorder and links a material to its supplier", async () => {
  setRoutes([
    {
      method: "GET",
      path: "/materials",
      respond: () => [
        material(1, "Black PLA"),
        material(2, "Resin", { stockout_status: "warning", weeks_of_supply: "3", current_qty: "900" }),
        material(3, "White PLA", {
          on_order_qty: "1000",
          current_qty: "900",
          stockout_status: "ok",
          weeks_of_supply: "12",
          weeks_of_supply_on_hand: "2",
        }),
        material(4, "Plenty", { current_qty: "9000", stockout_status: "ok", weeks_of_supply: "20" }),
      ],
    },
    { method: "GET", path: "/settings/forecast-settings", respond: () => ({ forecast_warning_weeks: "4" }) },
    { method: "GET", path: "/suppliers", respond: () => [{ id: 7, website_url: "acme.example" }] },
    { method: "GET", path: /.*/, respond: () => [] },
  ]);
  const router = createRouter({ routeTree, history: createMemoryHistory({ initialEntries: ["/materials"] }) });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router as never} />
    </QueryClientProvider>,
  );

  expect(await screen.findByRole("button", { name: "To reorder (3)" })).toBeInTheDocument();
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
    "Order now",
    "Order soon",
    "Already on order",
  ]);
  expect(screen.queryByText("Plenty")).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("link", { name: /Black PLA/ }));
  expect(await screen.findByRole("link", { name: /Open supplier site/ })).toHaveAttribute(
    "href",
    "https://acme.example/",
  );
});
