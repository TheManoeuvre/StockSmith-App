import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/client", async () => (await import("../../test/fakeBackend")).clientMock());
vi.mock("../../lib/tauri", () => ({
  getSettings: () => Promise.resolve({ backendUrl: "http://127.0.0.1:8000", sharedPassword: "x" }),
}));

const { setRoutes, calls, FakeApiError } = await import("../../test/fakeBackend");
const { DirtyRegistryProvider } = await import("../../hooks/useDirtyRegistry");
const { VariantAttributesEditor } = await import("./VariantAttributesEditor");

const PRODUCT = {
  id: 48,
  name: "Yoto Card Stand",
  sku: "SKU-0048",
  variant_attribute1_name: null,
  variant_attribute2_name: null,
  variant_attribute3_name: null,
} as never;

/**
 * What the server answers when two attributes both resolve a combination onto one
 * material — the case the dialog exists for. Shaped like services/variants.generate_variants'
 * 409 detail.
 */
const SHARED = {
  code: "shared_material_variants",
  message: "1 of 2 new variants would use the same material on more than one BOM line.",
  variants: [
    {
      variant_name: "Apple / Apple",
      message:
        "Variant 'Apple / Apple': Apple Green would be used by 2 BOM lines — Primary 'Apple' substituting " +
        "Latte Brown, and Accent 'Apple' substituting Ice Blue.",
    },
  ],
  new_variant_count: 2,
};

/** The other 409 a generate can answer: the result would breach a target store's limit. */
const OVER_LIMIT = {
  code: "platform_limit_conflicts",
  message: "This would exceed 1 platform limit. Nothing has been saved.",
  conflicts: [
    {
      platform: "etsy",
      field: "variation_attribute_max_count",
      resulting_count: 3,
      limit: 2,
      message: "This will result in 3 variation attributes; Etsy supports only 2.",
    },
  ],
};

function renderEditor(product: never = PRODUCT) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DirtyRegistryProvider>
        <VariantAttributesEditor product={product} />
      </DirtyRegistryProvider>
    </QueryClientProvider>
  );
}

const FILAMENT_CATEGORY = { id: 1, name: "Filament", tracks_colour: true, tracks_material_type: true };
const BLANKS_CATEGORY = { id: 2, name: "Blanks", tracks_colour: false, tracks_material_type: false };

let generateResponses: (() => unknown)[];

beforeEach(() => {
  generateResponses = [];
  setRoutes([
    { method: "GET", path: "/products/48/bom", respond: () => [] },
    // No variants yet, so the form opens expanded.
    { method: "GET", path: "/products/48/variants", respond: () => [] },
    { method: "GET", path: "/materials", respond: () => [] },
    { method: "GET", path: "/materials/colours", respond: () => [] },
    { method: "POST", path: "/products/48/variants/generate", respond: () => generateResponses.shift()!() },
  ]);
});

async function fillAndGenerate() {
  renderEditor();
  await userEvent.type(await screen.findByPlaceholderText("Size, Colour…"), "Primary");
  await userEvent.type(screen.getByPlaceholderText("Small, Medium, Large"), "Apple, Ash");
  await userEvent.click(screen.getByRole("button", { name: "Generate variants" }));
}

const generateCalls = () => calls.filter((c) => c.method === "POST" && c.path === "/products/48/variants/generate");

it("asks first, and re-submits with 'keep' when the user keeps the overlapping variants", async () => {
  generateResponses = [
    () => {
      throw new FakeApiError(409, SHARED.message, SHARED);
    },
    () => [],
  ];
  await fillAndGenerate();

  const dialog = await screen.findByRole("dialog", { name: "Same material on two lines" });
  expect(dialog).toHaveTextContent("1 of the 2 new variants");
  expect(dialog).toHaveTextContent("Apple / Apple");
  // The per-variant explanation names the rules, not just the material.
  expect(dialog).toHaveTextContent("Primary 'Apple' substituting Latte Brown");
  // A question, not a failure: the error banner stays empty.
  expect(screen.queryByText(SHARED.message)).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Keep it" }));

  await waitFor(() => expect(generateCalls()).toHaveLength(2));
  const [first, second] = generateCalls().map((c) => c.body as { on_shared_material: string; attributes: unknown });
  expect(first.on_shared_material).toBe("ask");
  expect(second.on_shared_material).toBe("keep");
  // Same rules both times — the answer changes only what's done with the overlap.
  expect(second.attributes).toEqual(first.attributes);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("re-submits with 'skip' when the user leaves them out", async () => {
  generateResponses = [
    () => {
      throw new FakeApiError(409, SHARED.message, SHARED);
    },
    () => [],
  ];
  await fillAndGenerate();

  await screen.findByRole("dialog", { name: "Same material on two lines" });
  await userEvent.click(screen.getByRole("button", { name: "Leave it out" }));

  await waitFor(() => expect(generateCalls()).toHaveLength(2));
  expect((generateCalls()[1].body as { on_shared_material: string }).on_shared_material).toBe("skip");
});

it("cancelling creates nothing and keeps the input", async () => {
  generateResponses = [
    () => {
      throw new FakeApiError(409, SHARED.message, SHARED);
    },
  ];
  await fillAndGenerate();

  await screen.findByRole("dialog", { name: "Same material on two lines" });
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(generateCalls()).toHaveLength(1);
  expect(screen.getByPlaceholderText("Small, Medium, Large")).toHaveValue("Apple, Ash");
});

it("asks before exceeding a platform limit, and re-submits with 'proceed'", async () => {
  generateResponses = [
    () => {
      throw new FakeApiError(409, OVER_LIMIT.message, OVER_LIMIT);
    },
    () => [],
  ];
  await fillAndGenerate();

  const dialog = await screen.findByRole("dialog", { name: "Over a platform limit" });
  expect(dialog).toHaveTextContent("This will result in 3 variation attributes; Etsy supports only 2.");
  expect(screen.queryByText(OVER_LIMIT.message)).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Save anyway" }));

  await waitFor(() => expect(generateCalls()).toHaveLength(2));
  const bodies = generateCalls().map((c) => c.body as { on_platform_conflict: string; on_shared_material: string });
  expect(bodies.map((b) => b.on_platform_conflict)).toEqual(["ask", "proceed"]);
  expect(bodies[1].on_shared_material).toBe("ask");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("keeps the shared-material answer when the platform question follows it", async () => {
  // The server asks about shared materials first (the count depends on the answer), so
  // the platform confirm has to carry "keep" forward rather than reopening that question.
  generateResponses = [
    () => {
      throw new FakeApiError(409, SHARED.message, SHARED);
    },
    () => {
      throw new FakeApiError(409, OVER_LIMIT.message, OVER_LIMIT);
    },
    () => [],
  ];
  await fillAndGenerate();

  await screen.findByRole("dialog", { name: "Same material on two lines" });
  await userEvent.click(screen.getByRole("button", { name: "Keep it" }));
  await screen.findByRole("dialog", { name: "Over a platform limit" });
  await userEvent.click(screen.getByRole("button", { name: "Save anyway" }));

  await waitFor(() => expect(generateCalls()).toHaveLength(3));
  const third = generateCalls()[2].body as { on_platform_conflict: string; on_shared_material: string };
  expect(third).toMatchObject({ on_shared_material: "keep", on_platform_conflict: "proceed" });
});

it("cancelling the platform question creates nothing", async () => {
  generateResponses = [
    () => {
      throw new FakeApiError(409, OVER_LIMIT.message, OVER_LIMIT);
    },
  ];
  await fillAndGenerate();

  await screen.findByRole("dialog", { name: "Over a platform limit" });
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(generateCalls()).toHaveLength(1);
});

it("shows any other generate failure as a plain error", async () => {
  generateResponses = [
    () => {
      throw new FakeApiError(400, "Attribute 'Primary' needs at least one value");
    },
  ];
  await fillAndGenerate();

  await screen.findByText("Attribute 'Primary' needs at least one value");
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("offers only active colours of the type, keeping the original", async () => {
  // Two whites of one type: the live Sunlu spool and a retired Bambu one. Only the live
  // one may become a variant option — a retired spool would otherwise show up as a second
  // "White" beside the original.
  const petg = { material_type_id: 3, category_id: 1, is_active: true };
  const sunluWhite = { id: 9, name: "Sunlu | PETG | Matte White", colour: "White", ...petg };
  const black = { id: 17, name: "Bambu Lab | PETG HF | Black", colour: "Black", ...petg };
  const retiredWhite = { id: 56, name: "Bambu Lab | PETG Basic | White", colour: "White", ...petg, is_active: false };
  setRoutes([
    { method: "GET", path: "/products/48/bom", respond: () => [{ id: 1, product_id: 48, material_id: 9, qty_required: "10" }] },
    { method: "GET", path: "/products/48/variants", respond: () => [] },
    { method: "GET", path: "/materials", respond: () => [sunluWhite, black, retiredWhite] },
    { method: "GET", path: "/material-categories", respond: () => [FILAMENT_CATEGORY] },
    { method: "GET", path: "/materials/colours", respond: () => [] },
  ]);
  renderEditor();
  await userEvent.type(await screen.findByPlaceholderText("Size, Colour…"), "Colour");
  await userEvent.click(screen.getByLabelText("Material driven by this attribute"));

  await screen.findByLabelText("Black");
  expect(screen.getByLabelText("White (original)")).toBeChecked();
  expect(screen.queryByLabelText("White")).toBeNull();
  expect(screen.getAllByRole("checkbox")).toHaveLength(4); // rule toggle, 2 colours, quantity toggle
});

it("tells two live colours of the same name apart, and lets both be ticked", async () => {
  // A second brand bought because the first ran out: two active whites. Labelled by
  // colour alone they are indistinguishable, and as attribute values they collide.
  const petg = { material_type_id: 3, category_id: 1, is_active: true };
  const sunluWhite = { id: 9, name: "Sunlu | PETG | Matte White", colour: "White", ...petg };
  const bambuWhite = { id: 56, name: "Bambu Lab | PETG Basic | White", colour: "White", ...petg };
  const black = { id: 17, name: "Bambu Lab | PETG HF | Black", colour: "Black", ...petg };
  setRoutes([
    { method: "GET", path: "/products/48/bom", respond: () => [{ id: 1, product_id: 48, material_id: 9, qty_required: "10" }] },
    { method: "GET", path: "/products/48/variants", respond: () => [] },
    { method: "GET", path: "/materials", respond: () => [sunluWhite, black, bambuWhite] },
    { method: "GET", path: "/material-categories", respond: () => [FILAMENT_CATEGORY] },
    { method: "GET", path: "/materials/colours", respond: () => [] },
  ]);
  renderEditor();
  await userEvent.type(await screen.findByPlaceholderText("Size, Colour…"), "Colour");
  await userEvent.click(screen.getByLabelText("Material driven by this attribute"));

  // Only the clashing colour gets the long form; Black stays as it was.
  await screen.findByLabelText("Black");
  expect(screen.getByLabelText("White: Sunlu | PETG | Matte White (original)")).toBeChecked();
  const bambu = screen.getByLabelText("White: Bambu Lab | PETG Basic | White");
  expect(bambu).not.toBeChecked();

  await userEvent.click(bambu);

  // Ticking the second must not replace the first.
  expect(bambu).toBeChecked();
  expect(screen.getByLabelText("White: Sunlu | PETG | Matte White (original)")).toBeChecked();
});

it("pools non-colour materials by category and labels them without the shared name prefix", async () => {
  // Blanks has no types and no colours: any blank may stand in for another, shown by what
  // tells them apart rather than a colour name.
  const blank = { category_id: 2, material_type_id: null, colour: null, is_active: true };
  const round = { id: 9, name: "Slate Coaster | Round Natural Edge | 10cm", ...blank };
  const square = { id: 10, name: "Slate Coaster | Square Natural Edge | 10x10cm", ...blank };
  const box = { id: 11, name: "Brown Box", category_id: 4, material_type_id: null, colour: null, is_active: true };
  setRoutes([
    { method: "GET", path: "/products/48/bom", respond: () => [{ id: 1, product_id: 48, material_id: 9, qty_required: "1" }] },
    { method: "GET", path: "/products/48/variants", respond: () => [] },
    { method: "GET", path: "/materials", respond: () => [round, square, box] },
    { method: "GET", path: "/material-categories", respond: () => [FILAMENT_CATEGORY, BLANKS_CATEGORY] },
    { method: "GET", path: "/materials/colours", respond: () => [] },
  ]);
  renderEditor();
  await userEvent.type(await screen.findByPlaceholderText("Size, Colour…"), "Shape");
  await userEvent.click(screen.getByLabelText("Material driven by this attribute"));

  expect(await screen.findByLabelText("Square Natural Edge | 10x10cm")).not.toBeChecked();
  expect(screen.getByLabelText("Round Natural Edge | 10cm (original)")).toBeChecked();
  expect(screen.queryByLabelText("Brown Box")).toBeNull(); // another category
});

describe("adding a value to an existing attribute", () => {
  const WITH_ATTRIBUTES = {
    ...(PRODUCT as object),
    variant_attribute1_name: "Colour",
    variant_attribute2_name: "Size",
  } as never;

  const variant = (id: number, colour: string, size: string) => ({
    id,
    product_id: 48,
    variant_name: `${colour} / ${size}`,
    attribute1_value: colour,
    attribute2_value: size,
    attribute3_value: null,
  });

  beforeEach(() => {
    setRoutes([
      { method: "GET", path: "/products/48/bom", respond: () => [] },
      {
        method: "GET",
        path: "/products/48/variants",
        respond: () => [
          variant(1, "Red", "Small"),
          variant(2, "Red", "Large"),
          variant(3, "Blue", "Small"),
          variant(4, "Blue", "Large"),
        ],
      },
      { method: "GET", path: "/materials", respond: () => [] },
      { method: "GET", path: "/materials/colours", respond: () => [] },
      { method: "POST", path: "/products/48/variants/generate", respond: () => [] },
    ]);
  });

  it("sends the existing sizes along with the new colour, so only Pink's combinations are created", async () => {
    renderEditor(WITH_ATTRIBUTES);
    // Variants exist, so the form starts collapsed.
    await userEvent.click(await screen.findByRole("button", { name: /Variant attributes/ }));

    expect(await screen.findByText(/Already has: Red, Blue\./)).toBeInTheDocument();
    expect(screen.getByText(/Already has: Small, Large\./)).toBeInTheDocument();

    const [colourBox] = screen.getAllByPlaceholderText("New values to add");
    await userEvent.type(colourBox, "Pink");
    await userEvent.click(screen.getByRole("button", { name: "Generate variants" }));

    await waitFor(() => expect(generateCalls()).toHaveLength(1));
    const body = generateCalls()[0].body as { attributes: { name: string; values: string[] }[] };
    expect(body.attributes.map((a) => [a.name, a.values])).toEqual([
      ["Colour", ["Red", "Blue", "Pink"]],
      ["Size", ["Small", "Large"]],
    ]);
  });

  it("won't generate until something new has been typed", async () => {
    renderEditor(WITH_ATTRIBUTES);
    await userEvent.click(await screen.findByRole("button", { name: /Variant attributes/ }));
    await screen.findByText(/Already has: Red, Blue\./);

    expect(screen.getByRole("button", { name: "Generate variants" })).toBeDisabled();
  });

  it("doesn't duplicate a value that is typed again, whatever its case", async () => {
    renderEditor(WITH_ATTRIBUTES);
    await userEvent.click(await screen.findByRole("button", { name: /Variant attributes/ }));

    const [colourBox] = await screen.findAllByPlaceholderText("New values to add");
    await userEvent.type(colourBox, "red, Pink");
    await userEvent.click(screen.getByRole("button", { name: "Generate variants" }));

    await waitFor(() => expect(generateCalls()).toHaveLength(1));
    const body = generateCalls()[0].body as { attributes: { values: string[] }[] };
    expect(body.attributes[0].values).toEqual(["Red", "Blue", "Pink"]);
  });
});
