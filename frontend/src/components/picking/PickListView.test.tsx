import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryHistory, createRouter } from "@tanstack/react-router";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { PickRun } from "../../api/pickRuns";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());
vi.mock("../../lib/tauri", () => ({
  getSettings: () => Promise.resolve({ backendUrl: "http://127.0.0.1:8000", sharedPassword: "x" }),
  backendHostname: () => Promise.resolve("127.0.0.1"),
}));

const { setRoutes, calls } = await import("../../test/fakeBackend");
const { routeTree } = await import("../../routeTree.gen");

const line = {
  material_id: null,
  product_id: 1,
  variant_id: null,
  sku: "BO",
  unit: "each",
  location_id: 3,
  state: "to_pick" as const,
  orders: [{ order_id: 7, ref: "1001", qty: "2" }],
  note: null,
};
const run: PickRun = {
  id: 4,
  created_at: "2026-12-28T09:00:00Z",
  finished_at: null,
  order_ids: [7],
  order_refs: ["1001"],
  lines: [
    { ...line, id: 1, name: "Bottle opener", location_path: ["Workshop", "Shelf A"], qty: "2.0000" },
    { ...line, id: 2, name: "Coaster", location_id: null, location_path: null, qty: "1.0000" },
    { ...line, id: 3, name: "Keyring", state: "already", location_id: null, location_path: null, qty: "1", note: "For Sam" },
  ],
};

beforeEach(() =>
  setRoutes([
    { method: "GET", path: "/pick-runs/4", respond: () => run },
    { method: "POST", path: /^\/pick-runs\/4\//, respond: () => run },
    { method: "GET", path: "/system/status", respond: () => ({ status: "ok" }) },
    { method: "GET", path: /.*/, respond: () => [] },
  ]),
);

async function open() {
  const router = createRouter({ routeTree, history: createMemoryHistory({ initialEntries: ["/pick-lists/4"] }) });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router as never} />
    </QueryClientProvider>,
  );
  await screen.findByRole("heading", { name: "Pick list #4" });
}

const posts = () => calls.filter((c) => c.method === "POST");

it("lists lines under their places, with what's already set aside apart", async () => {
  await open();
  const places = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  // Once on screen; the print copy is hidden from the accessibility tree.
  expect(places).toEqual(["Workshop › Shelf A", "No location recorded"]);
  expect(screen.getByText("0 of 2 moved to Awaiting Orders")).toBeInTheDocument();
  expect(screen.getAllByText(/Keyring ×1 for #1001: “For Sam”/).length).toBeGreaterThan(0);
});

it("ticks a line, and records a short find", async () => {
  await open();
  await userEvent.click(screen.getByRole("checkbox", { name: /Bottle opener/ }));
  await waitFor(() => expect(posts()[0]).toMatchObject({ path: "/pick-runs/4/lines/1/pick", body: { found: null } }));

  await userEvent.click(screen.getAllByRole("button", { name: "Not all there?" })[0]);
  await userEvent.type(screen.getByRole("textbox", { name: "How many Bottle opener did you find?" }), "1");
  await userEvent.click(screen.getByRole("button", { name: "OK" }));
  await waitFor(() => expect(posts()[1]).toMatchObject({ body: { found: "1" } }));
});

it("asks before finishing with lines not ticked", async () => {
  await open();
  await userEvent.click(screen.getByRole("button", { name: "Finish" }));
  expect(screen.getByText(/2 lines are not ticked/)).toBeInTheDocument();
  expect(posts()).toHaveLength(0);
});
