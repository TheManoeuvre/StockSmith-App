import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { PersonalisationText } from "./PersonalisationText";

afterEach(cleanup);

it("shows an uploaded file as a thumbnail that opens the original", () => {
  render(<PersonalisationText text="Photo: https://example.com/a.jpg" />);
  expect(screen.getByRole("img", { name: "file 1" }).getAttribute("src")).toBe("https://example.com/a.jpg");
  expect(screen.getByRole("link").getAttribute("href")).toBe("https://example.com/a.jpg");
});

it("falls back to the file link when it will not load as an image", () => {
  render(<PersonalisationText text="Design: https://example.com/a.pdf" />);
  fireEvent.error(screen.getByRole("img"));
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.getByRole("link").textContent).toBe("file 1");
});
