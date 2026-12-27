import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", async () => (await import("../test/fakeBackend")).clientMock());
vi.mock("@tanstack/react-router", async (original) => ({
  ...(await original<typeof import("@tanstack/react-router")>()),
  Link: ({ children }: { children: React.ReactNode }) => <a>{children}</a>,
}));
vi.mock("../components/help/HelpLink", () => ({ HelpLink: () => null }));

const { setRoutes, calls } = await import("../test/fakeBackend");
const { TopUpsPage } = await import("./top-ups");

const show = (topUps: unknown[]) => {
  setRoutes([
    { method: "GET", path: "/placements/top-ups", respond: () => topUps },
    { method: "POST", path: "/placements/move", respond: () => undefined },
    { method: "POST", path: "/placements/top-ups/skip", respond: () => undefined },
  ]);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TopUpsPage />
    </QueryClientProvider>,
  );
};

beforeEach(() => {
  calls.length = 0;
});

describe("TopUpsPage", () => {
  it("moves the amount the user settled on", async () => {
    show([
      {
        material_id: 1,
        product_id: null,
        variant_id: null,
        name: "Blank coasters",
        unit: "each",
        from_location_id: 2,
        from_path: ["Overflow"],
        to_location_id: 1,
        to_path: ["Box"],
        held: "5",
        max_qty: "20",
        qty: "15",
      },
    ]);
    fireEvent.change(await screen.findByLabelText("How much of Blank coasters to move"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Moved" }));

    await waitFor(() =>
      expect(calls.find((c) => c.path === "/placements/move")?.body).toMatchObject({
        material_id: 1,
        from_location_id: 2,
        to_location_id: 1,
        qty: "12",
      }),
    );
  });

  it("skips with the reminder ticked unless it is unticked", async () => {
    show([
      { material_id: 1, product_id: null, variant_id: null, name: "Wax", unit: "g", from_location_id: 2,
        from_path: ["Loft"], to_location_id: 1, to_path: ["Box"], held: "0", max_qty: "20", qty: "15", muted: null },
    ]);
    expect(await screen.findByLabelText("Remind me again")).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));

    await waitFor(() =>
      expect(calls.find((c) => c.path === "/placements/top-ups/skip")?.body).toMatchObject({
        material_id: 1,
        location_id: 1,
        remind: true,
      }),
    );
  });

  it("says how to get suggestions when there are none", async () => {
    show([]);
    expect(await screen.findByText(/Nothing needs topping up/)).toBeTruthy();
  });
});
