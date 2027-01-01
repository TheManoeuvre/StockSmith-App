import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { Order } from "../../api/types";
import { orderFulfilment } from "../../lib/orderFulfilment";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());

const { setRoutes, calls } = await import("../../test/fakeBackend");
const { PhonePacking } = await import("../phone/PhonePacking");
const { usePackPrint } = await import("./PackPrint");

const full = { ordered_qty: 1, allocated_qty: 1, shipped_qty: 0, needs_mapping: false };
const order = (over: Partial<Order>) => ({ status: "allocated", lines: [full], ...over }) as Order;

it("reads Awaiting packing, then Packed, and offers shipping either way", () => {
  const waiting = orderFulfilment(order({ box_label: "Small box × 1" }));
  expect(waiting).toMatchObject({ label: "Awaiting packing", detail: "Small box × 1", action: { kind: "pack" } });

  const packed = orderFulfilment(order({ packed_at: "2026-09-01T10:00:00Z" }));
  expect(packed).toMatchObject({ label: "Packed", action: { kind: "ship" } });

  // Can't be packed until the box is confirmed.
  expect(orderFulfilment(order({ needs_box_check: true })).action?.kind).toBe("ship");
});

const entry = {
  order_id: 7,
  ref: "E-7",
  platform: "etsy",
  due: null,
  shipping_profile_name: null,
  packed: false,
  box: "Small box × 1",
  lines: [{ id: 1, name: "Hex Planter", sku: "HEX-1", qty: 3, personalisation: "Sam" }],
};

beforeEach(() => {
  setRoutes([
    { method: "GET", path: "/orders/pack-list", respond: () => ({ orders: [entry], problems: [] }) },
    { method: "POST", path: "/orders/pack", respond: () => ({ order_ids: [7], problems: [] }) },
  ]);
});

it("shows one order to pack on the phone and marks it packed", async () => {
  const root = createRootRoute();
  const index = createRoute({ getParentRoute: () => root, path: "/", component: PhonePacking });
  const router = createRouter({ routeTree: root.addChildren([index]), history: createMemoryHistory() });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );

  expect(await screen.findByRole("heading", { name: "Pack #E-7" })).toBeDefined();
  expect(screen.getByText("Small box × 1")).toBeDefined();
  expect(screen.getByText("×3")).toBeDefined();

  await userEvent.click(screen.getByRole("button", { name: "Mark packed" }));
  await waitFor(() =>
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ order_ids: [7], packed: true }),
  );
});

it("only ever prints the latest sheet", () => {
  window.print = vi.fn();
  const first = renderHook(() => usePackPrint());
  const second = renderHook(() => usePackPrint());
  act(() => first.result.current.print({ orders: [], mode: "compact" }));
  act(() => second.result.current.print({ orders: [], mode: "pages" }));
  expect(first.result.current.sheet).toBeNull();
  expect(second.result.current.sheet).not.toBeNull();
});
