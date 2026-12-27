import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Split } from "../../api/locations";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());

const { setRoutes, calls } = await import("../../test/fakeBackend");
const { PutAwayModal } = await import("./PutAwayModal");

const loc = (id: number, name: string) => ({
  id,
  parent_id: null,
  name,
  code: `LOC-${String(id).padStart(6, "0")}`,
  notes: null,
  archived: false,
  own_items: 0,
  rolled_up_items: 0,
  needs_attention: false,
});
const TREE = {
  locations: [loc(1, "Box"), loc(2, "Overflow"), loc(3, "Awaiting Orders")],
  total_locations: 3,
  attention_locations: 0,
  empty_locations: 0,
  unplaced_items: 0,
  placeable_items: 1,
};
const split = (o: Partial<Split> = {}): Split => ({
  material_id: 1,
  product_id: null,
  variant_id: null,
  name: "Coasters",
  unit: "each",
  qty: "5",
  rows: [
    { location_id: 3, qty: "2", kind: "awaiting" },
    { location_id: 1, qty: "1", kind: "usual" },
    { location_id: 2, qty: "2", kind: "overflow" },
  ],
  ask: true,
  unplaced_item: false,
  ...o,
});

function show(splits: Split[], onClose = vi.fn()) {
  setRoutes([
    { method: "POST", path: "/placements/split/preview", respond: () => splits },
    { method: "POST", path: "/placements/split", respond: () => undefined },
    { method: "GET", path: "/locations", respond: () => TREE },
    { method: "PUT", path: "/placements/put-away-preference", respond: () => undefined },
  ]);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PutAwayModal title="Where did these go?" items={[{ ref: { material_id: 1 }, name: "Coasters", qty: 5 }]} onClose={onClose} />
    </QueryClientProvider>,
  );
  return onClose;
}

const applied = () => calls.find((c) => c.method === "POST" && c.path === "/placements/split");

beforeEach(() => {
  setRoutes([]);
  calls.length = 0;
});

describe("PutAwayModal", () => {
  it("fills in the split and sends it only once confirmed, with any change made", async () => {
    const onClose = show([split()]);
    expect(await screen.findByText("For waiting orders")).toBeInTheDocument();
    expect(screen.getByLabelText("How much of Coasters (1)")).toHaveValue(2);
    expect(applied()).toBeUndefined();

    fireEvent.change(screen.getByLabelText("How much of Coasters (3)"), { target: { value: "1" } });
    expect(screen.getByText("1 left unassigned", { exact: false })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Put away" }));

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(applied()?.body).toMatchObject({
      items: [
        {
          material_id: 1,
          qty: "5",
          rows: [
            { location_id: 3, qty: "2" },
            { location_id: 1, qty: "1" },
            { location_id: 2, qty: "1" },
          ],
        },
      ],
    });
  });

  it("closes itself when there is nothing to ask", async () => {
    const onClose = show([split({ ask: false })]);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("moves nothing on Not now, and remembers a ticked opt-out", async () => {
    const onClose = show([split({ unplaced_item: true, rows: [{ location_id: null, qty: "5", kind: "usual" }] })]);
    fireEvent.click(await screen.findByLabelText("Don’t ask about Coasters again"));
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ material_id: 1, ask: false });
    expect(applied()).toBeUndefined();
  });
});
