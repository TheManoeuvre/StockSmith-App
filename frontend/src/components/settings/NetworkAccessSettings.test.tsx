import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());

const tauri = {
  isDesktopApp: vi.fn(() => true),
  isHostDevice: vi.fn(() => Promise.resolve(true)),
  getSettings: vi.fn(() => Promise.resolve({ backendUrl: "http://127.0.0.1:8000", sharedPassword: "secret" })),
  saveSettings: vi.fn(() => Promise.resolve()),
  restartApp: vi.fn(() => Promise.resolve()),
};
vi.mock("../../lib/tauri", () => tauri);
// The help link needs a router, which these tests have no use for.
vi.mock("../help/HelpLink", () => ({ HelpLink: () => null }));

const { setRoutes } = await import("../../test/fakeBackend");
const { NetworkAccessSettings } = await import("./NetworkAccessSettings");

const OFF = { can_change: true, enabled: false, active: false, port: 8000, addresses: ["192.168.1.20"] };

function renderPanel(state: Record<string, unknown>) {
  setRoutes([
    { method: "GET" as const, path: "/network-access", respond: () => state },
    { method: "PUT" as const, path: "/network-access", respond: () => ({ ...state, enabled: true }) },
    { method: "POST" as const, path: "/network-access/reset-password", respond: () => ({ shared_password: "new" }) },
  ]);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <NetworkAccessSettings />
    </QueryClientProvider>
  );
}

describe("NetworkAccessSettings", () => {
  beforeEach(() => vi.clearAllMocks());

  it("asks for a restart after being turned on, with no code yet", async () => {
    renderPanel(OFF);
    const toggle = await screen.findByRole("checkbox");
    await waitFor(() => expect(toggle).not.toBeDisabled());
    await userEvent.click(toggle);

    await userEvent.click(await screen.findByRole("button", { name: "Restart now" }));
    expect(tauri.restartApp).toHaveBeenCalled();
    expect(screen.queryByRole("img", { name: /qr code/i })).not.toBeInTheDocument();
  });

  it("shows the code and address once running", async () => {
    renderPanel({ ...OFF, enabled: true, active: true });
    expect(await screen.findByRole("img", { name: /qr code/i })).toBeInTheDocument();
    expect(screen.getByText("http://192.168.1.20:8000")).toBeInTheDocument();
  });

  it("stores the new password after disconnecting everyone", async () => {
    renderPanel({ ...OFF, enabled: true, active: true });
    await userEvent.click(await screen.findByRole("button", { name: "Disconnect all devices" }));
    await userEvent.click(screen.getByRole("button", { name: "Disconnect" }));

    await waitFor(() =>
      expect(tauri.saveSettings).toHaveBeenCalledWith({ backendUrl: "http://127.0.0.1:8000", sharedPassword: "new" })
    );
  });

  it("is not offered away from the computer that runs StockSmith", async () => {
    tauri.isHostDevice.mockResolvedValueOnce(false);
    renderPanel(OFF);
    await waitFor(() => expect(tauri.isHostDevice).toHaveBeenCalled());
    expect(screen.queryByText("Phone and tablet access")).not.toBeInTheDocument();
  });
});
