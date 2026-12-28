import { getSettings, isDesktopApp } from "./tauri";

/**
 * Whether this is a phone or tablet browser with no working password: never paired, forgotten by
 * the browser, or disconnected from the PC. The desktop app never is, and nor is `vite dev`.
 */
export async function needsPairing(): Promise<boolean> {
  if (isDesktopApp() || !import.meta.env.PROD) return false;
  const { backendUrl, sharedPassword } = await getSettings();
  if (!backendUrl || !sharedPassword) return true;
  try {
    const response = await fetch(`${backendUrl}/api/v1/workspace`, {
      headers: { Authorization: `Bearer ${sharedPassword}` },
    });
    return response.status === 401;
  } catch {
    // The PC is off or unreachable: that is not a pairing problem.
    return false;
  }
}
