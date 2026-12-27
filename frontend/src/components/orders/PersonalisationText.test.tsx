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
  expect(screen.getByRole("link").textContent).toBe("file#1");
});

it("numbers several files in one row without repeating their labels", () => {
  const { container } = render(
    <PersonalisationText text="Name: Sam; Photo: https://x.test/1.jpg; Photo: https://x.test/2.jpg,https://x.test/3.jpg" />,
  );
  expect(screen.getAllByRole("img").map((i) => i.getAttribute("src"))).toEqual([
    "https://x.test/1.jpg",
    "https://x.test/2.jpg",
    "https://x.test/3.jpg",
  ]);
  expect(container.textContent).toBe("Name: Sam#1#2#3");
});
