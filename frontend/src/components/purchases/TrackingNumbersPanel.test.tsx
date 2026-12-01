import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";

import { TrackingNumbersPanel } from "./TrackingNumbersPanel";
import { purchasesApi } from "../../api/purchases";
import type { Purchase } from "../../api/types";

vi.mock("../../api/purchases", () => ({
  purchasesApi: { addTrackingNumber: vi.fn(), removeTrackingNumber: vi.fn(), carrierHint: vi.fn() },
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

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(purchasesApi.carrierHint).mockResolvedValue({ carrier: null, source: null });
});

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

it("pre-fills the carrier from a guess, labelled as an estimate", async () => {
  vi.mocked(purchasesApi.carrierHint).mockResolvedValue({ carrier: "DPD", source: "format" });
  renderPanel({ id: 7, supplier_id: 3, tracking_numbers: [] } as unknown as Purchase);
  await userEvent.type(screen.getByLabelText("Tracking number"), "12345678901234");
  await vi.waitFor(() => expect(screen.getByLabelText("Carrier")).toHaveValue("DPD"));
  expect(purchasesApi.carrierHint).toHaveBeenCalledWith("12345678901234", 3);
  expect(screen.getByText(/estimated from the number's format/i)).toBeInTheDocument();
});

it("says so when the carrier repeats what was chosen for this supplier before", async () => {
  vi.mocked(purchasesApi.carrierHint).mockResolvedValue({ carrier: "Yanwen", source: "history" });
  renderPanel({ id: 7, supplier_id: 3, tracking_numbers: [] } as unknown as Purchase);
  await userEvent.type(screen.getByLabelText("Tracking number"), "12345678901234");
  await vi.waitFor(() => expect(screen.getByLabelText("Carrier")).toHaveValue("Yanwen"));
  expect(screen.getByText(/matches your last similar number from this supplier/i)).toBeInTheDocument();
});

it("stops guessing once the user picks a carrier, and saves their choice", async () => {
  vi.mocked(purchasesApi.carrierHint).mockResolvedValue({ carrier: "DPD", source: "format" });
  vi.mocked(purchasesApi.addTrackingNumber).mockResolvedValue(base);
  renderPanel();
  await userEvent.type(screen.getByLabelText("Tracking number"), "12345678901234");
  await vi.waitFor(() => expect(screen.getByLabelText("Carrier")).toHaveValue("DPD"));

  await userEvent.clear(screen.getByLabelText("Carrier"));
  await userEvent.type(screen.getByLabelText("Carrier"), "Yanwen");
  await userEvent.type(screen.getByLabelText("Tracking number"), "5");
  await new Promise((r) => setTimeout(r, 400));
  expect(screen.getByLabelText("Carrier")).toHaveValue("Yanwen");
  expect(screen.queryByText(/estimated from/i)).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(purchasesApi.addTrackingNumber).toHaveBeenCalledWith(7, {
    tracking_number: "123456789012345",
    carrier: "Yanwen",
  });
});
