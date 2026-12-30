import { afterEach, describe, expect, it, vi } from "vitest";
import { pairWithLink } from "./needsPairing";
import { pairingUrl, passwordFromHash } from "./pairing";
import { getSettings } from "./tauri";

describe("pairing", () => {
  it("round-trips the password through the link", () => {
    const url = new URL(pairingUrl("192.168.1.20", 8000, "a b#c%d"));
    expect(url.origin).toBe("http://192.168.1.20:8000");
    expect(passwordFromHash(url.hash)).toBe("a b#c%d");
  });

  it("ignores other hashes and broken ones", () => {
    expect(passwordFromHash("#heading")).toBeNull();
    expect(passwordFromHash("#pair=")).toBeNull();
    expect(passwordFromHash("#pair=%")).toBeNull();
  });
});

describe("pairWithLink", () => {
  const link = pairingUrl("192.168.1.20", 8000, "a b#c");
  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("saves the password, pointed at whatever served the page", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}")));
    expect(await pairWithLink(` ${link}\n`)).toBe("paired");
    expect(await getSettings()).toEqual({ backendUrl: window.location.origin, sharedPassword: "a b#c" });
  });

  it("saves nothing when the link is wrong, old or the computer is away", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response("", { status: 401 }));
    vi.stubGlobal("fetch", fetch);
    expect(await pairWithLink("http://192.168.1.20:8000/")).toBe("not-a-link");
    expect(await pairWithLink(link)).toBe("rejected");
    fetch.mockRejectedValue(new TypeError("offline"));
    expect(await pairWithLink(link)).toBe("unreachable");
    expect(await getSettings()).toEqual({});
  });
});
