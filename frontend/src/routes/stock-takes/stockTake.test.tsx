import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  RouterProvider,
  createMemoryHistory,
  createRouter,
} from "@tanstack/react-router";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/client", async () =>
  (await import("../../test/fakeBackend")).clientMock(),
);
vi.mock("../../lib/tauri", () => ({
  getSettings: () =>
    Promise.resolve({ backendUrl: "http://test", sharedPassword: "pw" }),
  saveSettings: () => Promise.resolve(),
  pickFile: () => Promise.resolve(null),
  saveFileTo: () => Promise.resolve(null),
  restartApp: () => Promise.resolve(),
  backendHostname: () => Promise.resolve("127.0.0.1"),
  isDesktopApp: () => false,
}));

const { setRoutes, setFetchResponder, calls, fetchCalls } =
  await import("../../test/fakeBackend");
const { routeTree } = await import("../../routeTree.gen");

function line(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: 1,
    material_id: 1,
    product_id: null,
    variant_id: null,
    name: "Grey Resin",
    unit: "ml",
    section: "Materials",
    group: "resin",
    subgroup: "",
    expected_qty: "10.0000",
    allocated_qty_at_start: null,
    counted_qty: null,
    unmoved_since: null,
    notes: null,
    status: "pending",
    system_qty_at_approval: null,
    conflict_reason: null,
    delta: null,
    unit_cost: null,
    ...overrides,
  };
}

function take(lines: ReturnType<typeof line>[] = [line()], overrides: Record<string, unknown> = {}) {
  return {
    id: 1,
    status: "open",
    includes_materials: true,
    includes_products: false,
    overdue_only: false,
    scope_description: "All materials",
    started_at: "2026-08-16T10:00:00Z",
    closed_at: null,
    notes: null,
    open_days: 0,
    progress_status: "open",
    line_count: lines.length,
    counted_count: lines.filter((l) => l.counted_qty !== null).length,
    completed_count: lines.filter((l) => l.counted_qty !== null).length,
    pending_count: lines.filter((l) => l.counted_qty === null).length,
    conflict_count: 0,
    lines,
    ...overrides,
  };
}

function baseRoutes(detail = take()) {
  return [
    { method: "GET" as const, path: "/stock-takes/1", respond: () => detail },
    { method: "GET" as const, path: "/stock-takes", respond: () => [] },
    { method: "GET" as const, path: "/product-categories", respond: () => [] },
    { method: "GET" as const, path: "/dashboard/summary", respond: () => ({}) },
    {
      method: "PUT" as const,
      path: "/stock-takes/1/lines",
      respond: () => detail,
    },
    {
      method: "GET" as const,
      path: "/system/status",
      respond: () => ({ status: "ok" }),
    },
  ];
}

async function renderAt(path: string) {
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router as never} />
    </QueryClientProvider>,
  );
  // Generous timeout: the first render in a file resolves the whole lazy route tree.
  await screen.findByRole(
    "heading",
    { name: /Stock take #1/ },
    { timeout: 5000 },
  );
  return router;
}

beforeEach(() => {
  setRoutes(baseRoutes());
  setFetchResponder(null);
});

describe("count sheet", () => {
  const countInput = () => screen.getByRole("spinbutton");
  const saveButton = () => screen.getByRole("button", { name: "Save counts" });

  it("enables Save only once a count has been typed", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    expect(saveButton()).toBeDisabled();
    await user.type(countInput(), "8");
    expect(saveButton()).toBeEnabled();
  });

  it("clears a count back to null rather than sending zero", async () => {
    // The whole no-count-means-no-change rule rests on this distinction, and the form holds
    // counts as strings, so an emptied box reaching the server as 0 is a live possibility —
    // it would adjust the item to nothing and date it as counted.
    const user = userEvent.setup();
    setRoutes(
      baseRoutes(take([line({ counted_qty: "8.0000", status: "counted" })])),
    );
    await renderAt("/stock-takes/1");

    await user.clear(countInput());
    await user.click(saveButton());

    await waitFor(() =>
      expect(calls.some((c) => c.method === "PUT")).toBe(true),
    );
    const sent = calls.find((c) => c.method === "PUT")!.body as {
      lines: { counted_qty: string | null }[];
    };
    expect(sent.lines[0].counted_qty).toBeNull();
  });

  it("saves only the lines typed here, so counts made elsewhere are left alone", async () => {
    const user = userEvent.setup();
    setRoutes(baseRoutes(take([line(), line({ id: 2, name: "White Resin" })])));
    await renderAt("/stock-takes/1");

    await user.type(screen.getAllByRole("spinbutton")[1], "3");
    await user.click(saveButton());

    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    const sent = calls.find((c) => c.method === "PUT")!.body as { lines: { line_id: number }[] };
    expect(sent.lines.map((l) => l.line_id)).toEqual([2]);
  });

  it("blocks approving while counts are unsaved", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    await user.type(countInput(), "8");

    expect(
      screen.getByRole("button", { name: "Review and approve" }),
    ).toBeDisabled();
  });

  it("shows how much of the expected figure is already picked for orders", async () => {
    // Without this the shelf looks short and the count reads as a variance.
    setRoutes(
      baseRoutes(
        take([
          line({
            material_id: null,
            product_id: 1,
            name: "Boxed Coaster",
            unit: "each",
            allocated_qty_at_start: "5.0000",
          }),
        ]),
      ),
    );
    await renderAt("/stock-takes/1");

    expect(screen.getByText(/5 picked for orders/)).toBeInTheDocument();
  });

  it("marks lines nothing has moved since they were last counted", async () => {
    // These should already be at the figure on the sheet, so they're the quick ones —
    // worth saying so, otherwise every line looks equally demanding.
    setRoutes(baseRoutes(take([line({ unmoved_since: "2026-05-12T09:00:00Z" })])));
    await renderAt("/stock-takes/1");

    expect(screen.getByText(/no movement since/)).toBeInTheDocument();
  });

  it("says nothing about a line that has moved since its last count", async () => {
    await renderAt("/stock-takes/1");

    expect(screen.queryByText(/no movement since/)).not.toBeInTheDocument();
  });
});

describe("variance value", () => {
  it("prices the typed variance at the line's unit cost", async () => {
    const user = userEvent.setup();
    setRoutes(baseRoutes(take([line({ unit_cost: "2.5000" })])));
    await renderAt("/stock-takes/1");

    // Expected 10, counting 8 → delta -2 × £2.50.
    await user.type(screen.getByRole("spinbutton"), "8");

    expect(screen.getByText("\u2212\u00a35.00")).toBeInTheDocument();
  });

  it("shows no value for a line with no cost to price it with", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    await user.type(screen.getByRole("spinbutton"), "8");

    expect(screen.queryByText(/£/)).not.toBeInTheDocument();
  });
});

describe("settling flagged lines on the sheet", () => {
  const closedWithConflict = () =>
    take(
      [
        line({
          status: "conflict",
          counted_qty: "8.0000",
          conflict_reason: "Stock moved since the take started",
        }),
      ],
      { status: "closed", closed_at: "2026-08-17T09:00:00Z", conflict_count: 1 },
    );

  it("offers the three actions on a flagged line of a closed take", async () => {
    setRoutes(baseRoutes(closedWithConflict()));
    await renderAt("/stock-takes/1");

    expect(screen.getByRole("button", { name: "Use count" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Keep system" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Recount" })).toBeInTheDocument();
  });

  it("resolves the line against this take", async () => {
    const user = userEvent.setup();
    setRoutes([
      {
        method: "POST" as const,
        path: "/stock-takes/1/lines/1/resolve",
        respond: () => take(),
      },
      ...baseRoutes(closedWithConflict()),
    ]);
    await renderAt("/stock-takes/1");

    await user.click(screen.getByRole("button", { name: "Keep system" }));

    await waitFor(() =>
      expect(
        calls.some((c) => c.method === "POST" && c.path === "/stock-takes/1/lines/1/resolve"),
      ).toBe(true),
    );
    const sent = calls.find((c) => c.method === "POST")!.body as { action: string };
    expect(sent.action).toBe("accept_system");
  });

  it("offers nothing while the take is still open", async () => {
    setRoutes(
      baseRoutes(take([line({ status: "conflict" })], { conflict_count: 1 })),
    );
    await renderAt("/stock-takes/1");

    expect(screen.queryByRole("button", { name: "Keep system" })).not.toBeInTheDocument();
  });
});

describe("CSV import confirmation", () => {
  async function uploadFile(result: Record<string, unknown>) {
    setFetchResponder(() => result);
    const input = document.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    // fireEvent rather than user.upload: the input is deliberately hidden behind a styled
    // button, and userEvent refuses to interact with something it can't see.
    const file = new File(["line_id,counted_qty\n1,8\n"], "sheet.csv", {
      type: "text/csv",
    });
    Object.defineProperty(file, "arrayBuffer", {
      value: () => Promise.resolve(new ArrayBuffer(8)),
    });
    fireEvent.change(input, { target: { files: [file] } });
    await screen.findByRole("heading", { name: "Check before applying" });
  }

  it("previews without applying, then applies on confirm", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    await uploadFile({
      matched: 1,
      skipped_blank: 0,
      failed: [],
      applied: false,
    });

    // The first call must be a dry run — that is what makes the preview a preview.
    expect(fetchCalls[0].url).toContain("dry_run=true");
    expect(screen.getByText(/Nothing has been saved yet/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^Apply 1 count$/ }));

    await waitFor(() => expect(fetchCalls).toHaveLength(2));
    expect(fetchCalls[1].url).toContain("dry_run=false");
    expect(fetchCalls[1].url).toContain("on_error=skip");
  });

  it("offers to apply nothing when rows failed, and sends on_error=fail", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    await uploadFile({
      matched: 1,
      skipped_blank: 0,
      failed: [{ row: 3, error: "'oops' is not a number" }],
      applied: false,
    });

    // The failing row is named, because the point of the screen is knowing what to fix.
    expect(
      screen.getByText(/Row 3: 'oops' is not a number/),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Apply nothing/ }));

    await waitFor(() => expect(fetchCalls).toHaveLength(2));
    expect(fetchCalls[1].url).toContain("on_error=fail");
  });

  it("offers no all-or-nothing choice when every row parsed", async () => {
    await renderAt("/stock-takes/1");

    await uploadFile({
      matched: 2,
      skipped_blank: 0,
      failed: [],
      applied: false,
    });

    expect(
      screen.queryByRole("button", { name: /Apply nothing/ }),
    ).not.toBeInTheDocument();
  });

  it("says blank rows are left alone rather than counted as zero", async () => {
    await renderAt("/stock-takes/1");

    await uploadFile({
      matched: 1,
      skipped_blank: 2,
      failed: [],
      applied: false,
    });

    expect(
      screen.getByText(/aren't treated as a count of zero/),
    ).toBeInTheDocument();
  });

  it("cancelling applies nothing", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    await uploadFile({
      matched: 1,
      skipped_blank: 0,
      failed: [],
      applied: false,
    });
    const dialog = within(
      screen
        .getByRole("heading", { name: "Check before applying" })
        .closest("div")!.parentElement!,
    );
    await user.click(dialog.getByRole("button", { name: "Cancel" }));

    expect(fetchCalls).toHaveLength(1);
  });
});

describe("abandon", () => {
  it("deletes the take on confirm and returns to the list", async () => {
    const user = userEvent.setup();
    setRoutes([
      ...baseRoutes(),
      { method: "DELETE" as const, path: "/stock-takes/1", respond: () => undefined },
    ]);
    const router = await renderAt("/stock-takes/1");

    await user.click(screen.getByRole("button", { name: "Abandon stock take" }));
    await user.click(screen.getByRole("button", { name: "Abandon" }));

    await waitFor(() =>
      expect(
        calls.some((c) => c.method === "DELETE" && c.path === "/stock-takes/1"),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(router.state.location.pathname).toBe("/stock-takes"),
    );
  });

  it("offers no abandon control once the take is closed", async () => {
    // A closed take: the footer (and its abandon button) only renders while open.
    setRoutes(
      baseRoutes(
        take([line()], {
          status: "closed",
          closed_at: "2026-08-17T09:00:00Z",
        }),
      ),
    );
    await renderAt("/stock-takes/1");

    expect(
      screen.queryByRole("button", { name: "Abandon stock take" }),
    ).not.toBeInTheDocument();
  });
});

describe("grouping", () => {
  it("puts a heading above each group, and hides its rows when collapsed", async () => {
    const user = userEvent.setup();
    setRoutes([
      ...baseRoutes().filter((r) => r.path !== "/stock-takes/1"),
      {
        method: "GET" as const,
        path: "/stock-takes/1",
        respond: () =>
          take([
            line({
              id: 1,
              material_id: null,
              product_id: 5,
              name: "Slate Coaster — Round",
              unit: "each",
              section: "Products",
              group: "Coaster",
              subgroup: "COA-1",
            }),
            line({
              id: 2,
              material_id: null,
              product_id: 5,
              name: "Slate Coaster — Square",
              unit: "each",
              section: "Products",
              group: "Coaster",
              subgroup: "COA-1",
            }),
            line({
              id: 3,
              name: "Grey Resin",
              section: "Materials",
              group: "resin",
              subgroup: "",
            }),
          ]),
      },
    ]);

    await renderAt("/stock-takes/1");

    // The parent SKU is what a coaster's variants group under; a material with no type
    // says so rather than showing an empty heading.
    expect(screen.getByText("Coaster · COA-1")).toBeInTheDocument();
    expect(screen.getByText("resin")).toBeInTheDocument();
    expect(screen.getByText("counted 0 of 2")).toBeInTheDocument();
    expect(screen.getByText("Slate Coaster — Round")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Coaster · COA-1/ }));

    // Collapsing is what makes a two-hundred-line sheet workable one shelf at a time.
    expect(screen.queryByText("Slate Coaster — Round")).not.toBeInTheDocument();
    expect(screen.getByText("Grey Resin")).toBeInTheDocument();
  });
});

describe("count screen on a phone", () => {
  const counted = take([line({ counted_qty: "8.0000", status: "counted" })]);

  beforeEach(() => {
    window.matchMedia = ((query: string) => ({
      matches: query.includes("max-width"),
      addEventListener: () => {},
      removeEventListener: () => {},
    })) as unknown as typeof window.matchMedia;
    setRoutes([
      ...baseRoutes(),
      { method: "PATCH" as const, path: "/stock-takes/1/lines/1", respond: () => counted },
    ]);
    return () => {
      delete (window as { matchMedia?: unknown }).matchMedia;
    };
  });

  it("saves each count by itself, without a Save button", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    expect(screen.queryByRole("button", { name: "Save counts" })).not.toBeInTheDocument();
    expect(screen.getByText(/Expected 10/)).toBeInTheDocument();
    await user.type(screen.getByRole("spinbutton", { name: "Counted: Grey Resin" }), "8");
    await user.tab();

    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ counted_qty: "8", notes: null }));
    expect(await screen.findByText("All saved")).toBeInTheDocument();
    expect(screen.getByText("1 of 1")).toBeInTheDocument();
  });

  it("marks a match, a shortfall and a surplus", async () => {
    setRoutes(
      baseRoutes(
        take([
          line({ counted_qty: "10.0000", status: "counted" }),
          line({ id: 2, name: "White Resin", counted_qty: "7.0000", status: "counted" }),
          line({ id: 3, name: "Red Resin", counted_qty: "12.0000", status: "counted" }),
        ]),
      ),
    );
    await renderAt("/stock-takes/1");

    expect(screen.getByRole("img", { name: "Matches expected" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "3 fewer than expected" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "2 more than expected" })).toBeInTheDocument();
  });

  it("says to approve on the computer once everything is counted", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    await user.type(screen.getByRole("spinbutton"), "8");

    expect(screen.getByRole("status")).toHaveTextContent("approve this on your computer");
  });

  it("offers to try again when a count can't be saved", async () => {
    const user = userEvent.setup();
    setRoutes(baseRoutes()); // no PATCH route, so the save fails
    await renderAt("/stock-takes/1");

    await user.type(screen.getByRole("spinbutton"), "8");
    await user.tab();

    expect(await screen.findByRole("button", { name: /Try again/ })).toBeInTheDocument();
    expect(screen.getByRole("spinbutton")).toHaveValue(8);
  });
});

describe("phone home", () => {
  beforeEach(() => {
    window.matchMedia = (() => ({
      matches: true,
      addEventListener: () => {},
      removeEventListener: () => {},
    })) as unknown as typeof window.matchMedia;
    setRoutes([
      { method: "GET" as const, path: "/stock-takes", respond: () => [take(), take([line()], { id: 2, status: "closed" })] },
    ]);
    return () => {
      delete (window as { matchMedia?: unknown }).matchMedia;
    };
  });

  it.each(["/", "/orders", "/settings"])("shows only the open stock takes at %s", async (path) => {
    const router = createRouter({ routeTree, history: createMemoryHistory({ initialEntries: [path] }) });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={router as never} />
      </QueryClientProvider>,
    );

    expect(await screen.findByRole("link", { name: /Stock take #1/ }, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Stock take #2/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Orders" })).not.toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });
});

/** Answers the three layout queries as the given device would. */
function actAs(device: "phone" | "tablet" | "wide tablet") {
  window.matchMedia = ((query: string) => ({
    matches:
      device === "phone" ? query.includes("max-width") : query === "(pointer: coarse)" || (device === "wide tablet" && query.includes("min-width")),
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as unknown as typeof window.matchMedia;
  return () => {
    delete (window as { matchMedia?: unknown }).matchMedia;
  };
}

const resins = () =>
  [
    line({ counted_qty: "10.0000", status: "counted" }),
    line({ id: 2, name: "White Resin", counted_qty: "7.0000", status: "counted" }),
    line({ id: 3, name: "Red Resin", group: "pigment" }),
    // The fixture infers its blank count as always null.
  ] as unknown as ReturnType<typeof line>[];
/** Saving Red Resin, answering with it counted at 10. */
const saveRed = {
  method: "PATCH" as const,
  path: "/stock-takes/1/lines/3",
  respond: () => take(resins().map((l) => (l.id === 3 ? { ...l, counted_qty: "10.0000", status: "counted" } : l))),
};

describe("count screen filters", () => {
  beforeEach(() => {
    const restore = actAs("phone");
    setRoutes([...baseRoutes(take(resins())), saveRed]);
    return restore;
  });
  const shown = () => screen.queryAllByRole("spinbutton").map((box) => box.getAttribute("aria-label"));

  it("shows only what is left, or only the differences", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    await user.click(screen.getByRole("button", { name: /Not counted 1/ }));
    expect(shown()).toEqual(["Counted: Red Resin"]);
    await user.click(screen.getByRole("button", { name: /Differences 1/ }));
    expect(shown()).toEqual(["Counted: White Resin"]);
  });

  it("keeps a row on screen after it is counted, until the filter is chosen again", async () => {
    const user = userEvent.setup();
    await renderAt("/stock-takes/1");

    await user.click(screen.getByRole("button", { name: /Not counted/ }));
    await user.type(screen.getByRole("spinbutton"), "10");
    expect(shown()).toEqual(["Counted: Red Resin"]);
    await user.click(screen.getByRole("button", { name: /Not counted/ }));
    expect(screen.getByText("Everything is counted.")).toBeInTheDocument();
  });
});

describe("count screen on a tablet", () => {
  const info = [
    { line_id: 3, kept_in: "Workshop › Shelf A", last_counted_at: null, weekly_use: "40.0000", material_image_at: null, product_asset_id: null },
  ];
  const routes = () => [
    ...baseRoutes(take(resins())),
    saveRed,
    { method: "GET" as const, path: "/stock-takes/1/item-info", respond: () => info },
  ];

  it("lists the categories with their progress", async () => {
    const restore = actAs("tablet");
    setRoutes(routes());
    await renderAt("/stock-takes/1");

    const rail = screen.getByRole("navigation", { name: "Categories" });
    expect(within(rail).getByRole("button", { name: /resin/ })).toHaveTextContent("✓");
    expect(within(rail).getByRole("button", { name: /pigment/ })).toHaveTextContent("0/1");
    expect(screen.queryByRole("complementary", { name: "Selected item" })).not.toBeInTheDocument();
    restore();
  });

  it("counts from the number pad in landscape", async () => {
    const user = userEvent.setup();
    const restore = actAs("wide tablet");
    setRoutes(routes());
    await renderAt("/stock-takes/1");

    // The first uncounted line is selected, and described in the panel.
    const panel = screen.getByRole("complementary", { name: "Selected item" });
    expect(await within(panel).findByText("Workshop › Shelf A")).toBeInTheDocument();
    const box = screen.getByRole("textbox", { name: "Counted: Red Resin" });
    expect(box).toHaveAttribute("inputmode", "none");

    for (const key of ["1", "2", "Decimal point", "5"]) await user.click(within(panel).getByRole("button", { name: key }));
    expect(box).toHaveValue("12.5");
    await user.click(within(panel).getByRole("button", { name: "Delete" }));
    expect(box).toHaveValue("12.");
    await user.click(within(panel).getByRole("button", { name: /Same as expected/ }));
    expect(box).toHaveValue("10");
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ counted_qty: "10", notes: null }));
    restore();
  });
});

describe("suggested stock take", () => {
  const suggestion = {
    kind: "due",
    title: "Workshop › Oils rack",
    location_id: 7,
    items: [{ material_id: 1, product_id: null, variant_id: null, name: "Lavender", never_counted: true, days_overdue: null }],
    alternatives: 1,
    stats: { due: 9, never_counted: 4, counted_this_week: 2, waiting_takes: 0, awaiting_approval: 0, still_due: 9 },
  };
  const home = async (routes: Parameters<typeof setRoutes>[0]) => {
    setRoutes(routes);
    const router = createRouter({ routeTree, history: createMemoryHistory({ initialEntries: ["/"] }) });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={router as never} />
      </QueryClientProvider>,
    );
    await screen.findByRole("button", { name: "Start counting" }, { timeout: 5000 });
    return router;
  };
  // Before baseRoutes: the first match wins.
  const routes = (takes: unknown[] = [], data: unknown = suggestion) => [
    { method: "GET" as const, path: "/stock-takes", respond: () => takes },
    ...[10, 15].map((n) => ({ method: "GET" as const, path: `/stock-takes/suggestion?size=${n}&skip=0`, respond: () => data })),
    { method: "POST" as const, path: "/stock-takes", respond: () => ({ stock_take: take(), warnings: [] }) },
    ...baseRoutes(),
  ];

  beforeEach(() => {
    localStorage.clear();
    return actAs("phone");
  });

  it("starts exactly the suggested items at their shelf", async () => {
    const user = userEvent.setup();
    const router = await home(routes());
    expect(screen.getByText("Workshop › Oils rack")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Start counting" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/stock-takes/1"));
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
      location_id: 7,
      selected_items: [{ material_id: 1, product_id: null, variant_id: null }],
    });
  });

  it("remembers the size chosen", async () => {
    const user = userEvent.setup();
    await home(routes());

    await user.click(screen.getByRole("button", { name: "More items" }));

    expect(localStorage.getItem("stocksmith-suggestion-size")).toBe("15");
  });

  it("flags takes waiting for approval while more is due", async () => {
    const waiting = { ...suggestion, stats: { ...suggestion.stats, waiting_takes: 1 } };
    await home(routes([take([line({ counted_qty: "8.0000", status: "counted" })], { difference_count: 1 })], waiting));

    expect(screen.getByRole("alert")).toHaveTextContent("1 stock take is waiting");
    expect(screen.getByText("⚑ Waiting for approval")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start counting" })).toBeEnabled();
  });
});
