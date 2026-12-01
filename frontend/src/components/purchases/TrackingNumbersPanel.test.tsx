import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";

import { TrackingNumbersPanel } from "./TrackingNumbersPanel";
import { purchasesApi } from "../../api/purchases";
import type { Purchase } from "../../api/types";

vi.mock("../../api/purchases", () => ({
  purchasesApi: { addTrackingNumber: vi.fn(), removeTrackingNumber: vi.fn() },
}));

const base = { id: 7, tracking_numbers: [] } as unknown as Purchase;

function renderPanel(purchase: Purchase = base) {
  const onChanged = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TrackingNumbersPanel purchase={purchase} onChanged={onChanged} />
    </QueryClientProvider>,
  );
  return { onChanged };
}

beforeEach(() => vi.clearAllMocks());

it("adds a tracking number with an optional carrier", async () => {
  vi.mocked(purchasesApi.addTrackingNumber).mockResolvedValue(base);
  const { onChanged } = renderPanel();
  await userEvent.type(screen.getByLabelText("Tracking number"), "AB123");
  await userEvent.type(screen.getByLabelText("Carrier"), "DPD");
  await userEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(purchasesApi.addTrackingNumber).toHaveBeenCalledWith(7, { tracking_number: "AB123", carrier: "DPD" });
  await vi.waitFor(() => expect(onChanged).toHaveBeenCalled());
});

it("shows awaiting vs delivered, and won't remove a delivered number", () => {
  renderPanel({
    id: 7,
    tracking_numbers: [
      { id: 1, purchase_id: 7, tracking_number: "AB123", carrier: null, delivered_at: null },
      { id: 2, purchase_id: 7, tracking_number: "CD456", carrier: "DPD", delivered_at: "2026-12-02T12:00:00Z" },
    ],
  } as unknown as Purchase);
  expect(screen.getByText("Awaiting")).toBeInTheDocument();
  expect(screen.getByText("Delivered 2026-12-02")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Remove tracking number AB123" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Remove tracking number CD456" })).toBeDisabled();
});
