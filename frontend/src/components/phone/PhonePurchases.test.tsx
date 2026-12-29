import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());
vi.mock("../../hooks/useDevice", () => ({ useDevice: () => ({ kind: "phone", wide: false }) }));

const { setRoutes, calls } = await import("../../test/fakeBackend");
const { routeTree } = await import("../../routeTree.gen");

function line(id: number, materialId: number, outstanding: string) {
  return {
    id,
    purchase_id: 1,
    material_id: materialId,
    qty: outstanding,
    total_cost: "10",
    closed_at: null,
    received_qty: "0",
    outstanding_qty: outstanding,
    receipts: [],
  };
}

const purchase = {
  id: 1,
  supplier_name: "Acme",
  supplier_order_number: "AC-1",
  order_date: "2026-01-01",
  expected_arrival_date: "2026-01-08",
  status: "ordered",
  tracking_numbers: [{ id: 5, tracking_number: "TRACK123", carrier: null, delivered_at: null }],
  lines: [line(11, 1, "48"), line(12, 2, "96")],
};

function open(path: string, extra: Parameters<typeof setRoutes>[0] = []) {
  setRoutes([
    ...extra,
    // Nothing to ask about unless a test says otherwise.
    { method: "POST", path: "/placements/split/preview", respond: () => [] },
    { method: "GET", path: "/purchases", respond: () => [purchase] },
    { method: "GET", path: "/purchases/1", respond: () => purchase },
    { method: "POST", path: "/purchases/1/receipts", respond: () => purchase },
    {
      method: "GET",
      path: "/materials",
      respond: () => [
        { id: 1, name: "Jar", unit: "each" },
        { id: 2, name: "Lid", unit: "each" },
      ],
    },
    { method: "GET", path: /.*/, respond: () => [] },
  ]);
  const router = createRouter({ routeTree, history: createMemoryHistory({ initialEntries: [path] }) });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router as never} />
    </QueryClientProvider>,
  );
}

it("lists open purchases and finds one by tracking number", async () => {
  open("/purchases");
  expect(await screen.findByRole("link", { name: /Acme/ })).toHaveTextContent("1 parcel awaited");
  expect(screen.getByRole("heading", { name: "Overdue" })).toBeInTheDocument();
  await userEvent.type(screen.getByRole("searchbox"), "nothing");
  expect(screen.getByText("No purchases match.")).toBeInTheDocument();
  await userEvent.clear(screen.getByRole("searchbox"));
  await userEvent.type(screen.getByRole("searchbox"), "track1");
  expect(screen.getByRole("link", { name: /Acme/ })).toBeInTheDocument();
});

it("records a short delivery only once it is confirmed", async () => {
  open("/purchases/1");
  await userEvent.click(await screen.findByRole("button", { name: "Receive delivery" }));

  const jar = within(await screen.findByRole("group", { name: "Jar" }));
  await userEvent.click(jar.getByRole("button", { name: "One fewer" }));
  const lid = within(screen.getByRole("group", { name: "Lid" }));
  await userEvent.click(lid.getByRole("button", { name: "None" }));
  await userEvent.click(lid.getByRole("button", { name: "Not coming" }));

  await userEvent.click(screen.getByRole("button", { name: "Review delivery" }));
  expect(screen.getByRole("region", { name: "Still on order" })).toHaveTextContent("Jar");
  expect(screen.getByRole("region", { name: "Not coming, will be closed" })).toHaveTextContent("Lid");
  expect(calls.some((c) => c.method === "POST")).toBe(false);

  await userEvent.click(screen.getByRole("button", { name: "Confirm delivery" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Delivery recorded");
  expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
    tracking_number_id: 5,
    lines: [{ line_id: 11, qty: "47" }],
    close_line_ids: [12],
  });
});

it("asks where the delivery went straight after confirming", async () => {
  const place = (id: number, name: string) => ({ id, parent_id: null, name, code: `L${id}`, archived: false });
  open("/purchases/1", [
    {
      method: "POST",
      path: "/placements/split/preview",
      respond: () => [
        {
          material_id: 1,
          product_id: null,
          variant_id: null,
          name: "Jar",
          unit: "each",
          qty: "48",
          rows: [{ location_id: 1, qty: "48", kind: "usual" }],
          ask: true,
          unplaced_item: false,
        },
      ],
    },
    { method: "POST", path: "/placements/split", respond: () => undefined },
    { method: "GET", path: "/locations", respond: () => ({ locations: [place(1, "Shelf"), place(2, "Loft")] }) },
  ]);
  await userEvent.click(await screen.findByRole("button", { name: "Receive delivery" }));
  await userEvent.click(screen.getByRole("button", { name: "Review delivery" }));
  await userEvent.click(screen.getByRole("button", { name: "Confirm delivery" }));

  await userEvent.click(await screen.findByRole("button", { name: "Where Jar goes" }));
  await userEvent.click(screen.getByRole("button", { name: "Loft" }));
  await userEvent.click(screen.getByRole("button", { name: "Put away" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Delivery recorded");
  expect(calls.find((c) => c.path === "/placements/split")?.body).toMatchObject({
    items: [{ material_id: 1, rows: [{ location_id: 2, qty: "48" }] }],
  });
});
