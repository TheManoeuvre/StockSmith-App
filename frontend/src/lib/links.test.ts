import { expect, it } from "vitest";
import { webUrl } from "./links";

it("opens only web addresses", () => {
  expect(webUrl("https://example.com/a")).toBe("https://example.com/a");
  expect(webUrl("www.example.com")).toBe("https://www.example.com/");
  expect(webUrl("javascript:alert(1)")).toBeNull();
  expect(webUrl("  ")).toBeNull();
});
