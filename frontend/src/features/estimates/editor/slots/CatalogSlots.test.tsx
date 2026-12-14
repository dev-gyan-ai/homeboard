import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { ITEMS, mix, page } from "@/features/catalog/items/testData";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, makeEstimate } from "../../header/testData";
import { GROUP_ID, LINE_1_ID, LINE_2_ID, makeLine, makeSheet, SHEET } from "../../sheet/testData";

const GET = `GET /api/v1/estimates/${ESTIMATE_ID}`;
const FROM_CATALOG = `POST /api/v1/estimates/${ESTIMATE_ID}/lines/from-catalog`;
const SOURCES = `GET /api/v1/estimates/${ESTIMATE_ID}/catalog-sources`;
const APPLY = `POST /api/v1/estimate-lines/${LINE_1_ID}/apply-catalog-price`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

const linked = makeSheet({
  lines: [
    makeLine({ cost_type: "material", catalog_item_id: "i-1", unit_cost: "19.99" }),
    makeLine({ id: LINE_2_ID, position: 1, description: "Haul away" }),
  ],
});
const source = (over = {}) => ({
  line_id: LINE_1_ID,
  catalog_item_id: "i-1",
  item_name: "Concrete mix",
  item_archived: false,
  catalog_unit_cost: "21.5",
  price_differs: true,
  ...over,
});

function open(
  role: BuilderRole,
  routes: Parameters<typeof stubApi>[0] = {},
  sheet = linked,
  editable = true,
) {
  const estimate = makeEstimate({ editable });
  const api = stubApi({
    [GET]: () => jsonResponse(estimate),
    [`GET ${SHEET}`]: () => jsonResponse({ ...sheet, estimate }),
    [ITEMS]: () => jsonResponse(page([mix])),
    ...routes,
  });
  renderRoute(`/estimates/${ESTIMATE_ID}`, signedInAs(role));
  return api;
}

describe("Add from catalog button (S2-007 AC1, AC5, AC6)", () => {
  it("adds the chosen items with base_version and refreshes the sheet", async () => {
    let body: Record<string, unknown> = {};
    const after = makeSheet({
      lines: [...linked.lines, makeLine({ id: "new", description: "Concrete mix" })],
    });
    open("project_manager", {
      [FROM_CATALOG]: async (request) => {
        body = (await request.json()) as Record<string, unknown>;
        return jsonResponse({ ...after, estimate: { ...after.estimate, lock_version: 9 } });
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Add from catalog" }));
    await userEvent.click(await screen.findByRole("checkbox", { name: "Concrete mix" }));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 item" }));
    await waitFor(() => {
      expect(body).toEqual({
        group_id: GROUP_ID,
        new_group_name: null,
        items: [{ catalog_item_id: "i-1", quantity: "1" }],
        base_version: linked.estimate.lock_version,
      });
    });
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Add 1 item" })).not.toBeInTheDocument();
    });
    expect(await screen.findByRole("group", { name: "Line: Concrete mix" })).toBeInTheDocument();
  });

  it("keeps the picker open with plain wording when an item is gone (404)", async () => {
    open("owner", {
      [FROM_CATALOG]: () =>
        errorResponse(404, "not_found", "raw validator text", {
          details: [{ field: "body.items[0].catalog_item_id", message: "x", code: "not_found" }],
        }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Add from catalog" }));
    await userEvent.click(await screen.findByRole("checkbox", { name: "Concrete mix" }));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 item" }));
    expect(await screen.findByText(/no longer in the catalog/)).toBeInTheDocument();
    expect(screen.queryByText("raw validator text")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add 1 item" })).toBeInTheDocument();
  });

  it("is hidden when the estimate is read-only (Office, non-Draft)", async () => {
    open("office", {}, linked, false);
    await screen.findByRole("group", { name: "Line: Remove drywall" });
    expect(screen.queryByRole("button", { name: "Add from catalog" })).not.toBeInTheDocument();
  });
});

describe("Line catalog info (S2-007 AC2, AC3, AC4)", () => {
  it("shows the source item, cost type, the price hint and nothing for hand-typed lines", async () => {
    open("owner", { [SOURCES]: () => jsonResponse([source()]) });
    const item = (await screen.findByRole("group", { name: "Line: Remove drywall" })).closest(
      "li, article, div[role=group]",
    );
    expect(item).not.toBeNull();
    expect(await screen.findByText(/From catalog: Concrete mix/)).toBeInTheDocument();
    expect(screen.getAllByText("Material").length).toBeGreaterThan(0);
    expect(screen.getByText("Catalog price is now $21.50")).toBeInTheDocument();
    expect(screen.getAllByText(/From catalog:/)).toHaveLength(1);
  });

  it("notes an archived item and offers no update for it", async () => {
    open("owner", { [SOURCES]: () => jsonResponse([source({ item_archived: true })]) });
    expect(await screen.findByText(/From catalog: Concrete mix \(archived\)/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Update to catalog price" }),
    ).not.toBeInTheDocument();
  });

  it("shows no hint when the price is the same", async () => {
    open("owner", { [SOURCES]: () => jsonResponse([source({ price_differs: false })]) });
    await screen.findByText(/From catalog:/);
    expect(screen.queryByText(/Catalog price is now/)).not.toBeInTheDocument();
  });

  it("updates one line on request only, with base_version, and refreshes (AC3)", async () => {
    let calls = 0;
    let body: Record<string, unknown> = {};
    const updated = makeSheet({
      lines: [
        makeLine({ cost_type: "material", catalog_item_id: "i-1", unit_cost: "21.50" }),
        linked.lines[1] as never,
      ],
    });
    let sourceState = source();
    const api = open("project_manager", {
      [SOURCES]: () => jsonResponse([sourceState]),
      [APPLY]: async (request) => {
        calls += 1;
        body = (await request.json()) as Record<string, unknown>;
        sourceState = source({ price_differs: false, catalog_unit_cost: "21.50" });
        return jsonResponse(updated);
      },
    });
    await screen.findByText("Catalog price is now $21.50");
    expect(calls).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: "Update to catalog price" }));
    await waitFor(() => {
      expect(body).toEqual({ base_version: linked.estimate.lock_version });
    });
    await waitFor(() => {
      expect(screen.queryByText(/Catalog price is now/)).not.toBeInTheDocument();
    });
    expect(calls).toBe(1);
    expect(api.count(SOURCES)).toBeGreaterThan(1);
  });

  it("shows a plain message when the item was archived meanwhile (409)", async () => {
    const spy = vi.spyOn(toast, "error");
    open("owner", {
      [SOURCES]: () => jsonResponse([source()]),
      [APPLY]: () => errorResponse(409, "item_archived", "This catalog item is archived"),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Update to catalog price" }));
    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith(
        "That catalog item is archived, so its price can't be applied.",
      );
    });
  });

  it("offers no update action when the estimate is read-only", async () => {
    open("office", { [SOURCES]: () => jsonResponse([source()]) }, linked, false);
    expect(await screen.findByText("Catalog price is now $21.50")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Update to catalog price" }),
    ).not.toBeInTheDocument();
  });

  it("shows no catalog info and never asks for sources without financials.view", async () => {
    const estimate = makeEstimate();
    const api = stubApi({
      [GET]: () => jsonResponse(estimate),
      [`GET ${SHEET}`]: () => jsonResponse({ ...linked, estimate }),
      [SOURCES]: () => jsonResponse([source()]),
    });
    const base = signedInAs("owner");
    renderRoute(`/estimates/${ESTIMATE_ID}`, {
      me: base.me,
      currentOrgs: base.currentOrgs.map((org) => ({
        ...org,
        permissions: org.permissions.filter((p) => p !== "financials.view"),
      })),
    });
    await screen.findByRole("group", { name: "Line: Remove drywall" });
    expect(api.count(SOURCES)).toBe(0);
    expect(screen.queryByText(/From catalog:/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Catalog price is now/)).not.toBeInTheDocument();
  });
});
