import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { COST_CODES, concrete } from "@/features/catalog/cost-codes/testData";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, makeEstimate } from "../header/testData";
import type { Estimate } from "../header/queries";
import {
  GROUP_2_ID,
  GROUP_ID,
  LINE_1_ID,
  LINE_2_ID,
  SHEET,
  WORKED_TOTALS,
  makeGroup,
  makeLine,
  makeSheet,
} from "./testData";
import type { EstimateSheet } from "./types";

const GET_ESTIMATE = `GET /api/v1/estimates/${ESTIMATE_ID}`;
const GET_SHEET = `GET ${SHEET}`;
const PATCH_LINE_1 = `PATCH /api/v1/estimate-lines/${LINE_1_ID}`;
const PATCH_LINE_2 = `PATCH /api/v1/estimate-lines/${LINE_2_ID}`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function open(
  sheet: EstimateSheet,
  role: "owner" | "office" | "project_manager" = "owner",
  extra: Record<string, (request: Request) => Response | Promise<Response>> = {},
  estimate: Estimate = sheet.estimate,
) {
  const api = stubApi({
    [GET_ESTIMATE]: () => jsonResponse(estimate),
    [GET_SHEET]: () => jsonResponse(sheet),
    [COST_CODES]: () => jsonResponse([concrete]),
    ...extra,
  });
  return { api, ...renderRoute(`/estimates/${ESTIMATE_ID}`, signedInAs(role)) };
}

async function setQuantity(input: HTMLElement, value: string) {
  await userEvent.clear(input);
  await userEvent.type(input, `${value}{Enter}`);
}

async function line(name: string) {
  return within(await screen.findByRole("group", { name: `Line: ${name}` }));
}

describe("totals and amounts (S2-006 AC1, AC4, AC5)", () => {
  it("shows the worked example exactly as the server sent it", async () => {
    open(makeSheet());
    const demo = await line("Remove drywall");
    expect(demo.getByText("$49.98")).toBeInTheDocument();
    expect(demo.getByText("$7.50")).toBeInTheDocument();
    expect(demo.getByText("$57.48")).toBeInTheDocument();
    const totals = within(await screen.findByTestId("totals-rows"));
    for (const text of ["$149.98", "$17.50", "11.67%", "10.45%", "$167.48"]) {
      expect(totals.getAllByText(text).length).toBeGreaterThan(0);
    }
    const group = within(screen.getByRole("region", { name: "Demolition" }));
    expect(group.getByText("Cost $149.98 · Price $167.48")).toBeInTheDocument();
    expect(screen.getByTestId("totals-bar-total")).toHaveTextContent("$167.48");
  });

  it("does no number parsing for money", async () => {
    const parse = vi.spyOn(Number, "parseFloat");
    const global = vi.spyOn(globalThis, "parseFloat");
    open(makeSheet());
    await line("Remove drywall");
    expect(parse).not.toHaveBeenCalled();
    expect(global).not.toHaveBeenCalled();
  });

  it("the phone totals bar expands and collapses (AC12)", async () => {
    open(makeSheet());
    await line("Remove drywall");
    const toggle = screen.getByRole("button", { name: /^Total/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });

  it("marks a custom markup and shows the inherited one as Global (AC3)", async () => {
    open(makeSheet());
    const custom = await line("Remove drywall");
    expect(custom.getByText("Custom")).toBeInTheDocument();
    expect(custom.getByRole("button", { name: "Use global" })).toBeInTheDocument();
    const inherited = await line("Haul away");
    expect(inherited.queryByText("Custom")).not.toBeInTheDocument();
    expect(inherited.getByText("Global 10.00%")).toBeInTheDocument();
  });

  it("lines use numeric keypads and 44 px fields (AC12)", async () => {
    open(makeSheet());
    const demo = await line("Remove drywall");
    for (const label of ["Quantity", "Unit cost", "Markup"]) {
      expect(demo.getByLabelText(label)).toHaveAttribute("inputmode", "decimal");
    }
    expect(demo.getByLabelText("Quantity")).toHaveClass("h-11");
  });
});

describe("editing a line (S2-006 AC2, AC3, AC7)", () => {
  it("saves a quantity on blur with base_version and shows the recomputed line", async () => {
    let body: Record<string, unknown> = {};
    const updated = makeSheet({
      lines: [
        makeLine({ quantity: "3.000", cost: "59.97", markup: "9.00", price: "68.97" }),
        makeSheet().lines[1] as never,
      ],
      totals: { ...WORKED_TOTALS, grand_total: "179.00" },
    });
    updated.estimate = makeEstimate({ lock_version: 4 });
    const { api } = open(makeSheet(), "owner", {
      [PATCH_LINE_1]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(updated);
      },
    });
    const demo = await line("Remove drywall");
    const quantity = demo.getByLabelText("Quantity");
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "3");
    await userEvent.tab();
    expect(await screen.findByText("$68.97")).toBeInTheDocument();
    expect(body).toEqual({ quantity: "3", base_version: 3 });
    expect(api.count(PATCH_LINE_1)).toBe(1);
    expect(screen.getByTestId("totals-bar-total")).toHaveTextContent("$179.00");
  });

  it("saves on Enter once, not again on blur", async () => {
    const { api } = open(makeSheet(), "owner", {
      [PATCH_LINE_1]: () => jsonResponse(makeSheet({}, { lock_version: 4 })),
    });
    const quantity = (await line("Remove drywall")).getByLabelText("Quantity");
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "1{Enter}");
    await userEvent.tab();
    await waitFor(() => {
      expect(api.count(PATCH_LINE_1)).toBe(1);
    });
  });

  it("rejects bad input with a field message and sends nothing", async () => {
    const { api } = open(makeSheet());
    const demo = await line("Remove drywall");
    const cost = demo.getByLabelText("Unit cost");
    await userEvent.clear(cost);
    await userEvent.type(cost, "abc");
    await userEvent.tab();
    expect(await demo.findByText("Enter an amount like 1250.00")).toBeInTheDocument();
    expect(api.count(PATCH_LINE_1)).toBe(0);
    const description = demo.getByLabelText("Description");
    await userEvent.clear(description);
    await userEvent.tab();
    expect(await demo.findByText("Enter a description")).toBeInTheDocument();
    expect(api.count(PATCH_LINE_1)).toBe(0);
  });

  it("Use global sends markup_pct null", async () => {
    let body: Record<string, unknown> = {};
    open(makeSheet(), "owner", {
      [PATCH_LINE_1]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(makeSheet({}, { lock_version: 4 }));
      },
    });
    await userEvent.click(
      (await line("Remove drywall")).getByRole("button", { name: "Use global" }),
    );
    await waitFor(() => {
      expect(body).toEqual({ markup_pct: null, base_version: 3 });
    });
  });

  it("shows plain wording for a server rejection, never the server text", async () => {
    open(makeSheet(), "owner", {
      [PATCH_LINE_1]: () => errorResponse(422, "total_too_large", "numeric overflow xyz"),
    });
    const demo = await line("Remove drywall");
    const qty = demo.getByLabelText("Quantity");
    await userEvent.clear(qty);
    await userEvent.type(qty, "9");
    await userEvent.tab();
    expect(
      await demo.findByText("That change would make the estimate total too large."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/numeric overflow/)).not.toBeInTheDocument();
  });

  it("serialises edits: the second waits and uses the newer lock_version", async () => {
    const bodies: Record<string, unknown>[] = [];
    let releaseFirst: () => void = () => undefined;
    const first = new Promise<void>((resolve) => {
      releaseFirst = resolve;
    });
    let calls = 0;
    const { api } = open(makeSheet(), "owner", {
      [PATCH_LINE_1]: async (request) => {
        bodies.push((await request.clone().json()) as Record<string, unknown>);
        calls += 1;
        if (calls === 1) await first;
        return jsonResponse(makeSheet({}, { lock_version: 3 + calls }));
      },
      [PATCH_LINE_2]: async (request) => {
        bodies.push((await request.clone().json()) as Record<string, unknown>);
        return jsonResponse(makeSheet({}, { lock_version: 5 }));
      },
    });
    const one = (await line("Remove drywall")).getByLabelText("Quantity");
    const two = (await line("Haul away")).getByLabelText("Quantity");
    await setQuantity(one, "1");
    await setQuantity(two, "1");
    await waitFor(() => {
      expect(api.count(PATCH_LINE_1)).toBe(1);
    });
    expect(api.count(PATCH_LINE_2)).toBe(0);
    releaseFirst();
    await waitFor(() => {
      expect(api.count(PATCH_LINE_2)).toBe(1);
    });
    expect(bodies.map((b) => b["base_version"])).toEqual([3, 4]);
  });

  it("a stale save shows the reload toast and Reload refetches (AC7)", async () => {
    const error = vi.spyOn(toast, "error");
    const { api } = open(makeSheet(), "owner", {
      [PATCH_LINE_1]: () => errorResponse(409, "estimate_stale", "internal"),
    });
    await setQuantity((await line("Remove drywall")).getByLabelText("Quantity"), "1");
    await waitFor(() => {
      expect(error).toHaveBeenCalledTimes(1);
    });
    const [message, options] = error.mock.calls[0] ?? [];
    expect(message).toBe("This estimate changed, reload to continue");
    const action = options?.action;
    if (!action || typeof action !== "object" || !("onClick" in action)) {
      throw new Error("expected a Reload action");
    }
    const before = api.count(GET_SHEET);
    action.onClick(new MouseEvent("click") as never);
    await waitFor(() => {
      expect(api.count(GET_SHEET)).toBeGreaterThan(before);
    });
  });

  it("a locked estimate refetches so the page turns read-only (AC8)", async () => {
    let sent = false;
    const { api } = open(makeSheet(), "owner", {
      [GET_ESTIMATE]: () =>
        jsonResponse(sent ? makeEstimate({ status: "sent", editable: false }) : makeEstimate()),
      [PATCH_LINE_1]: () => {
        sent = true;
        return errorResponse(409, "estimate_locked", "raw");
      },
    });
    await setQuantity((await line("Remove drywall")).getByLabelText("Quantity"), "1");
    expect(
      await screen.findByText("This estimate is Sent. Create a new version to change it."),
    ).toBeInTheDocument();
    expect(api.count(GET_ESTIMATE)).toBeGreaterThan(1);
  });
});

describe("line menu, groups and adding (S2-006 AC2, AC6, AC13)", () => {
  it("duplicates, moves and deletes lines through the menu", async () => {
    const calls: { key: string; body: unknown }[] = [];
    const groups = [makeGroup(), makeGroup({ id: GROUP_2_ID, name: "Framing", position: 1 })];
    const sheet = makeSheet({ groups });
    let version = 3;
    const record = (key: string) => async (request: Request) => {
      const text = await request.clone().text();
      calls.push({ key, body: text ? (JSON.parse(text) as unknown) : null });
      version += 1;
      return jsonResponse(makeSheet({ groups }, { lock_version: version }));
    };
    open(sheet, "owner", {
      [`POST /api/v1/estimate-lines/${LINE_1_ID}/duplicate`]: record("duplicate"),
      [`POST /api/v1/estimate-lines/${LINE_1_ID}/move`]: record("move"),
      [`DELETE /api/v1/estimate-lines/${LINE_1_ID}`]: record("delete"),
    });
    const menu = async (item: string) => {
      await userEvent.click(
        await screen.findByRole("button", { name: "Line actions for Remove drywall" }),
      );
      await userEvent.click(await screen.findByRole("menuitem", { name: item }));
    };
    await menu("Duplicate");
    await menu("Move down");
    await menu("Framing");
    await menu("Delete");
    await waitFor(() => {
      expect(calls.map((c) => c.key)).toEqual(["duplicate", "move", "move", "delete"]);
    });
    expect(calls[0]?.body).toEqual({ base_version: 3 });
    expect(calls[1]?.body).toEqual({ group_id: GROUP_ID, position: 1, base_version: 4 });
    expect(calls[2]?.body).toEqual({ group_id: GROUP_2_ID, position: 0, base_version: 5 });
  });

  it("asks before deleting a group with lines and deletes with base_version", async () => {
    let query: URLSearchParams | undefined;
    const { api } = open(makeSheet(), "owner", {
      [`DELETE /api/v1/estimate-groups/${GROUP_ID}`]: (request) => {
        query = new URL(request.url).searchParams;
        return jsonResponse(makeSheet({ groups: [], lines: [] }, { lock_version: 4 }));
      },
    });
    await userEvent.click(
      await screen.findByRole("button", { name: "Group actions for Demolition" }),
    );
    await userEvent.click(await screen.findByRole("menuitem", { name: "Delete group" }));
    expect(
      await screen.findByText("This also deletes its 2 lines. This can't be undone."),
    ).toBeInTheDocument();
    expect(api.count(`DELETE /api/v1/estimate-groups/${GROUP_ID}`)).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: "Delete group" }));
    expect(await screen.findByText("Add your first group")).toBeInTheDocument();
    expect(query?.get("base_version")).toBe("3");
  });

  it("renames and reorders groups", async () => {
    const sheet = makeSheet({
      groups: [makeGroup(), makeGroup({ id: GROUP_2_ID, name: "Framing", position: 1 })],
    });
    const bodies: Record<string, unknown>[] = [];
    open(sheet, "owner", {
      [`PATCH /api/v1/estimate-groups/${GROUP_ID}`]: async (request) => {
        bodies.push((await request.clone().json()) as Record<string, unknown>);
        return jsonResponse(makeSheet({}, { lock_version: 4 }));
      },
      [`POST /api/v1/estimates/${ESTIMATE_ID}/groups/reorder`]: async (request) => {
        bodies.push((await request.clone().json()) as Record<string, unknown>);
        return jsonResponse(makeSheet({}, { lock_version: 5 }));
      },
    });
    await userEvent.click(
      await screen.findByRole("button", { name: "Move group Demolition down" }),
    );
    await waitFor(() => {
      expect(bodies).toHaveLength(1);
    });
    expect(bodies[0]).toEqual({ group_ids: [GROUP_2_ID, GROUP_ID], base_version: 3 });
    await userEvent.click(screen.getByRole("button", { name: "Group actions for Demolition" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Rename" }));
    const input = screen.getByLabelText("Group name");
    await userEvent.clear(input);
    await userEvent.type(input, "Demo{Enter}");
    await waitFor(() => {
      expect(bodies).toHaveLength(2);
    });
    expect(bodies[1]).toMatchObject({ name: "Demo" });
  });

  it("an empty estimate offers Add your first group and a one-tap Add line", async () => {
    const posts: Record<string, unknown>[] = [];
    open(
      makeSheet({ groups: [], lines: [], totals: { ...WORKED_TOTALS, grand_total: "0.00" } }),
      "owner",
      {
        [`POST /api/v1/estimates/${ESTIMATE_ID}/lines`]: async (request) => {
          posts.push((await request.clone().json()) as Record<string, unknown>);
          return jsonResponse(makeSheet({}, { lock_version: 4 }));
        },
      },
    );
    expect(await screen.findByText("Add your first group")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add line" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Add line" }));
    expect(dialog.getByText("It will be added to General.")).toBeInTheDocument();
    await userEvent.type(dialog.getByLabelText("Description"), "Demo wall");
    await userEvent.click(dialog.getByRole("button", { name: /^Cost code/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Concrete/ }));
    await userEvent.type(dialog.getByLabelText("Unit cost"), "19.99");
    await userEvent.click(dialog.getByRole("button", { name: "Add line" }));
    await waitFor(() => {
      expect(posts).toHaveLength(1);
    });
    expect(posts[0]).toMatchObject({
      group_id: null,
      description: "Demo wall",
      cost_code_id: concrete.id,
      quantity: "1",
      unit: "ea",
      unit_cost: "19.99",
      markup_pct: null,
      base_version: 3,
    });
  });

  it("validates a new line before sending it", async () => {
    const { api } = open(makeSheet());
    await userEvent.click(await screen.findByRole("button", { name: "Add line to Demolition" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Add line" }));
    await userEvent.click(dialog.getByRole("button", { name: "Add line" }));
    expect(await dialog.findByText("Enter a description")).toBeInTheDocument();
    expect(dialog.getByText("Choose a cost code")).toBeInTheDocument();
    expect(api.count(`POST /api/v1/estimates/${ESTIMATE_ID}/lines`)).toBe(0);
  });

  it("adds a group by cost code", async () => {
    let body: Record<string, unknown> = {};
    open(makeSheet({ groups: [], lines: [] }), "owner", {
      [`POST /api/v1/estimates/${ESTIMATE_ID}/groups`]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(makeSheet({}, { lock_version: 4 }));
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Add group" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Add group" }));
    await userEvent.click(dialog.getByRole("button", { name: "By cost code" }));
    await userEvent.click(dialog.getByRole("button", { name: /^Cost code division/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Concrete/ }));
    await userEvent.click(dialog.getByRole("button", { name: "Add group" }));
    await waitFor(() => {
      expect(body).toEqual({ name: null, cost_code_id: concrete.id, base_version: 3 });
    });
  });

  it("lists optional items and alternates in their own sections", async () => {
    open(
      makeSheet({
        lines: [
          makeLine(),
          makeLine({
            id: LINE_2_ID,
            description: "Skylight",
            line_type: "optional",
            counted: false,
          }),
          makeLine({ id: "x3", description: "Granite", line_type: "alternate", counted: false }),
        ],
      }),
    );
    expect(await screen.findByRole("button", { name: "Optional items (1)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Alternates (1)" })).toBeInTheDocument();
    expect((await line("Skylight")).getByText("Not counted in totals")).toBeInTheDocument();
  });
});

describe("read-only views (S2-006 AC8, AC9)", () => {
  it("a Sent estimate shows a banner and no edit controls", async () => {
    const sheet = makeSheet({}, { status: "sent", editable: false });
    open(sheet);
    expect(
      await screen.findByText("This estimate is Sent. Create a new version to change it."),
    ).toBeInTheDocument();
    const demo = await line("Remove drywall");
    expect(demo.queryByLabelText("Quantity")).not.toBeInTheDocument();
    expect(demo.getByText("$57.48")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add group" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Line actions/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Group actions/ })).not.toBeInTheDocument();
  });

  it("Office sees the read-only view with a Read-only notice", async () => {
    open(makeSheet({}, { editable: false }), "office");
    expect(await screen.findByText(/^Read-only:/)).toBeInTheDocument();
    await line("Remove drywall");
    expect(screen.queryByRole("button", { name: "Add group" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Quantity")).not.toBeInTheDocument();
  });

  it("shows an error with Try again when the lines fail to load", async () => {
    open(makeSheet(), "owner", {
      [GET_SHEET]: () => errorResponse(500, "internal_error", "boom"),
    });
    expect(await screen.findByText("We couldn't load the lines")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("header saves share the queue and stale handling (S2-006 review A-F1..A-F3)", () => {
  it("a header save and a line save in flight together use consecutive versions", async () => {
    const versions: unknown[] = [];
    let releaseHeader: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      releaseHeader = resolve;
    });
    let current = makeEstimate();
    const { api } = open(makeSheet(), "owner", {
      [GET_SHEET]: () => jsonResponse({ ...makeSheet(), estimate: current }),
      [`PATCH /api/v1/estimates/${ESTIMATE_ID}`]: async (request) => {
        versions.push(((await request.clone().json()) as Record<string, unknown>)["base_version"]);
        await held;
        current = makeEstimate({ name: "Kitchen 2", lock_version: 4 });
        return jsonResponse(current);
      },
      [PATCH_LINE_1]: async (request) => {
        versions.push(((await request.clone().json()) as Record<string, unknown>)["base_version"]);
        return jsonResponse(makeSheet({}, { lock_version: 5 }));
      },
    });
    const name = await screen.findByLabelText("Name");
    await userEvent.type(name, "2");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await setQuantity((await line("Remove drywall")).getByLabelText("Quantity"), "1");
    await waitFor(() => {
      expect(versions).toEqual([3]);
    });
    expect(api.count(PATCH_LINE_1)).toBe(0);
    releaseHeader();
    await waitFor(() => {
      expect(versions).toEqual([3, 4]);
    });
  });

  it("after a stale save the typed value is dropped and the message is not repeated inline", async () => {
    open(makeSheet(), "owner", {
      [PATCH_LINE_1]: () => errorResponse(409, "estimate_stale", "internal"),
    });
    const demo = await line("Remove drywall");
    const quantity = demo.getByLabelText("Quantity");
    await setQuantity(quantity, "7");
    await waitFor(() => {
      expect(quantity).toHaveValue("2.500");
    });
    expect(demo.queryByText("This estimate changed, reload to continue")).not.toBeInTheDocument();
  });

  it("add line shows plain wording, never the server text, for a server-only error", async () => {
    open(makeSheet(), "owner", {
      [`POST /api/v1/estimates/${ESTIMATE_ID}/lines`]: () =>
        errorResponse(422, "validation_error", "Value error, raw pydantic text", {
          details: [
            { field: "body.description", message: "Value error, raw pydantic text", code: "x" },
          ],
        }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Add line to Demolition" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Add line" }));
    await userEvent.type(dialog.getByLabelText("Description"), "Wall");
    await userEvent.click(dialog.getByRole("button", { name: /^Cost code/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Concrete/ }));
    await userEvent.type(dialog.getByLabelText("Unit cost"), "5");
    await userEvent.click(dialog.getByRole("button", { name: "Add line" }));
    expect(await dialog.findByText("Check this value.")).toBeInTheDocument();
    expect(screen.queryByText(/raw pydantic text/)).not.toBeInTheDocument();
  });
});
