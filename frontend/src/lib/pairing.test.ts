import { describe, expect, it } from "vitest";
import { pairingUrl, passwordFromHash } from "./pairing";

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
