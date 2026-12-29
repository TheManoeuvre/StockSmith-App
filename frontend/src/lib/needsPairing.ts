import { passwordFromHash } from "./pairing";
import { getSettings, isDesktopApp, saveSettings } from "./tauri";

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

export type PairResult = "paired" | "not-a-link" | "rejected" | "unreachable";

/**
 * Connect with a link pasted into the pairing screen. An iPhone home screen web app needs this: it
 * doesn't share Safari's storage, and the camera always opens the QR code in Safari.
 *
 * Only the password is taken from the link. The backend is whatever served this page.
 */
export async function pairWithLink(link: string): Promise<PairResult> {
  const start = link.indexOf("#pair=");
  const sharedPassword = start < 0 ? null : passwordFromHash(link.slice(start).trim());
  if (!sharedPassword) return "not-a-link";
  const backendUrl = window.location.origin;
  try {
    const response = await fetch(`${backendUrl}/api/v1/workspace`, {
      headers: { Authorization: `Bearer ${sharedPassword}` },
    });
    if (response.status === 401) return "rejected";
    if (!response.ok) return "unreachable";
  } catch {
    return "unreachable";
  }
  await saveSettings({ backendUrl, sharedPassword });
  return "paired";
}
