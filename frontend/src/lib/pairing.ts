/**
 * Connecting a phone or tablet: the PC shows a QR code holding its address and the password, and
 * the device opens it in a browser.
 *
 * The password travels after the "#", which browsers never send to a server, so it stays out of
 * request logs.
 */
const PAIR_PREFIX = "#pair=";

export function pairingUrl(address: string, port: number, password: string): string {
  return pairingUrlFor(`http://${address}:${port}`, password);
}

export function pairingUrlFor(origin: string, password: string): string {
  return `${origin}/${PAIR_PREFIX}${encodeURIComponent(password)}`;
}

export function passwordFromHash(hash: string): string | null {
  if (!hash.startsWith(PAIR_PREFIX)) return null;
  try {
    return decodeURIComponent(hash.slice(PAIR_PREFIX.length)) || null;
  } catch {
    return null;
  }
}
