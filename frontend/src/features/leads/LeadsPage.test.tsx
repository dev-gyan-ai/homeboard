import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, stubApi } from "@/test/api";
import { orgA, signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute, testMe } from "@/test/render";
import { LEADS, TEAM, leadPage, makeLead, makeLeadItem, sam, team } from "./testData";
import { getLeadsPrefs, leadsPrefsKey, setLeadsPrefs } from "./viewPreference";

const dana = makeLeadItem();
const lee = makeLeadItem({
  id: "0198f0a0-0000-7000-8000-00000000d002",
  title: "Lee addition",
  status: "won",
  source: "home_show",
  project_type: "addition",
  estimated_value: null,
  confidence: null,
  projected_sale_date: null,
  salesperson: sam,
  primary_contact: null,
});

function paramsOf(call: { request: Request }) {
  return new URL(call.request.url).searchParams;
}

function listCalls(api: ReturnType<typeof stubApi>) {
  // The "possible spam to review" hint asks for one row (limit=1); the list never does.
  return api.calls
    .filter((c) => c.key === LEADS)
    .map(paramsOf)
    .filter((p) => p.get("limit") !== "1");
}

function lastListCall(api: ReturnType<typeof stubApi>) {
  const calls = listCalls(api);
  return calls[calls.length - 1] as URLSearchParams;
}

function stubList(handler: (params: URLSearchParams) => Response) {
  return stubApi({
    [LEADS]: (request) => handler(new URL(request.url).searchParams),
    [TEAM]: () => jsonResponse(team),
  });
}

async function openList(path = "/leads", role: BuilderRole = "owner") {
  const result = renderRoute(path, signedInAs(role));
  await screen.findByRole("heading", { level: 1, name: "Leads" });
  return result;
}

describe("Lead list (S1-003 AC4, AC11)", () => {
  it("shows cards below md, a table from md, and the open pipeline total from the API", async () => {
    stubList(() =>
      jsonResponse(
        leadPage([dana, lee], {
          total_count: 2,
          estimated_value_total: "25000.50",
          open_estimated_value_total: "1234567.05",
        }),
      ),
    );
    await openList();
    const cards = await screen.findByRole("list", { name: "Leads" });
    expect(cards).toHaveClass("md:hidden");
    const first = within(cards).getAllByRole("listitem")[0] as HTMLElement;
    const link = within(first).getByRole("link", { name: "Dana kitchen" });
    expect(link).toHaveAttribute("href", "/leads/0198f0a0-0000-7000-8000-00000000d001");
    expect(link).toHaveClass("min-h-11");
    expect(within(first).getByText("New")).toBeInTheDocument();
    expect(within(first).getByText("$25,000.50")).toBeInTheDocument();
    expect(within(first).getByText("60%")).toBeInTheDocument();
    expect(within(first).getByText("Mar 15, 2027")).toBeInTheDocument();
    expect(within(first).getByText("Dana Homeowner")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Leads table" });
    expect(table.closest(".md\\:block")).toHaveClass("hidden");
    expect(within(table).getByText("Won")).toBeInTheDocument();
    // The footer uses the API's string total (all filtered open leads), never a sum of the page.
    expect(screen.getByText("Open pipeline: $1,234,567.05")).toBeInTheDocument();
    expect(screen.getByText("2 leads")).toBeInTheDocument();
  });

  it("filters by several statuses, source, salesperson and project type, and keeps them in the URL", async () => {
    const api = stubList(() => jsonResponse(leadPage([dana])));
    const { router } = await openList();
    await screen.findAllByRole("link", { name: "Dana kitchen" });

    await userEvent.click(screen.getByRole("checkbox", { name: "Won" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "New" }));
    await waitFor(() => {
      expect(lastListCall(api).getAll("status")).toEqual(["new", "won"]);
    });
    expect(router.state.location.search).toMatchObject({ status: ["new", "won"] });

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Source" }), "referral");
    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: "Project type" }),
      "kitchen",
    );
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Salesperson" }), sam.id);
    await waitFor(() => {
      const params = lastListCall(api);
      expect(params.get("source")).toBe("referral");
      expect(params.get("project_type")).toBe("kitchen");
      expect(params.get("salesperson_id")).toBe(sam.id);
      expect(params.getAll("status")).toEqual(["new", "won"]);
    });
    expect(router.state.location.search).toMatchObject({
      source: "referral",
      projectType: "kitchen",
      salespersonId: sam.id,
    });

    await userEvent.click(screen.getByRole("checkbox", { name: "New" }));
    await waitFor(() => {
      expect(lastListCall(api).getAll("status")).toEqual(["won"]);
    });
  });

  it("reads filters and sort from the URL (round trip) and ignores invalid values", async () => {
    const api = stubList(() => jsonResponse(leadPage([dana])));
    await openList(
      `/leads?status=${encodeURIComponent('["lost","banana","new"]')}&source=referral&projectType=nope&sort=estimated_value&order=asc&q=oak`,
    );
    await screen.findAllByRole("link", { name: "Dana kitchen" });
    const params = listCalls(api)[0] as URLSearchParams;
    expect(params.getAll("status")).toEqual(["new", "lost"]);
    expect(params.get("source")).toBe("referral");
    expect(params.get("project_type")).toBeNull();
    expect(params.get("sort")).toBe("estimated_value");
    expect(params.get("order")).toBe("asc");
    expect(params.get("q")).toBe("oak");
    expect(screen.getByRole("checkbox", { name: "New" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Lost" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Won" })).not.toBeChecked();
    expect(screen.getByRole("combobox", { name: "Sort by" })).toHaveValue("estimated_value:asc");
    expect(screen.getByRole("searchbox", { name: "Search leads" })).toHaveValue("oak");
  });

  it("ignores a search with control characters in the URL instead of failing (review A2)", async () => {
    const api = stubList(() => jsonResponse(leadPage([dana])));
    await openList("/leads?source=referral&q=%01");
    await screen.findAllByRole("link", { name: "Dana kitchen" });
    const params = listCalls(api)[0] as URLSearchParams;
    expect(params.get("q")).toBeNull();
    expect(params.get("source")).toBe("referral");
    expect(screen.getByRole("searchbox", { name: "Search leads" })).toHaveValue("");
    expect(screen.queryByText(/couldn't load your leads/i)).not.toBeInTheDocument();
  });

  it("sorts by estimated value and projected sale date", async () => {
    const api = stubList(() => jsonResponse(leadPage([dana])));
    await openList();
    await screen.findAllByRole("link", { name: "Dana kitchen" });
    expect(lastListCall(api).get("sort")).toBe("created_at");
    expect(lastListCall(api).get("order")).toBe("desc");
    const sort = screen.getByRole("combobox", { name: "Sort by" });
    await userEvent.selectOptions(sort, "estimated_value:desc");
    await waitFor(() => {
      expect(lastListCall(api).get("sort")).toBe("estimated_value");
    });
    await userEvent.selectOptions(sort, "projected_sale_date:asc");
    await waitFor(() => {
      expect(lastListCall(api).get("sort")).toBe("projected_sale_date");
      expect(lastListCall(api).get("order")).toBe("asc");
    });
  });

  it("searches after a short pause with one request", async () => {
    const api = stubList((params) =>
      jsonResponse(leadPage(params.get("q") === "oak st" ? [dana] : [dana, lee])),
    );
    const { router } = await openList();
    await screen.findAllByRole("link", { name: "Lee addition" });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search leads" }), "oak st");
    await waitFor(() => {
      expect(screen.queryAllByRole("link", { name: "Lee addition" })).toHaveLength(0);
    });
    expect(router.state.location.search).toMatchObject({ q: "oak st" });
    expect(listCalls(api).map((p) => p.get("q"))).toEqual([null, "oak st"]);
  });

  it("puts the filters behind a Filters toggle on phones", async () => {
    stubList(() => jsonResponse(leadPage([dana])));
    await openList("/leads?source=referral");
    const toggle = screen.getByRole("button", { name: "Filters (1)" });
    expect(toggle).toHaveClass("md:hidden");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    const panel = document.getElementById(toggle.getAttribute("aria-controls") ?? "");
    expect(panel).toHaveClass("hidden", "md:flex");
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(panel).not.toHaveClass("hidden");
    // Every status choice is a 44 px row.
    expect(screen.getByText("Proposal Sent").closest("label")).toHaveClass("min-h-11");
  });

  it("loads the next page", async () => {
    const api = stubList((params) =>
      params.get("cursor") === "c2"
        ? jsonResponse(leadPage([lee], { total_count: 2 }))
        : jsonResponse(leadPage([dana], { next_cursor: "c2", total_count: 2 })),
    );
    await openList();
    await screen.findAllByRole("link", { name: "Dana kitchen" });
    await userEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findAllByRole("link", { name: "Lee addition" })).not.toHaveLength(0);
    expect(screen.getAllByRole("link", { name: "Dana kitchen" })).not.toHaveLength(0);
    expect(listCalls(api)).toHaveLength(2);
  });

  it("shows an error with a retry button", async () => {
    let fail = true;
    stubApi({
      [LEADS]: () => (fail ? new Response(null, { status: 502 }) : jsonResponse(leadPage([dana]))),
      [TEAM]: () => jsonResponse(team),
    });
    await openList();
    expect(await screen.findByText("We couldn't load your leads.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findAllByRole("link", { name: "Dana kitchen" })).not.toHaveLength(0);
  });
});

describe("Lead list empty states (S1-003 AC12)", () => {
  it("prompts to add the first lead when there are none", async () => {
    stubList(() => jsonResponse(leadPage([])));
    await openList();
    expect(await screen.findByText("No leads yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add your first lead" })).toHaveAttribute(
      "href",
      "/leads/new",
    );
    expect(screen.queryByText("No leads match these filters")).not.toBeInTheDocument();
  });

  it("says no leads match and Clear filters resets the URL params", async () => {
    const api = stubList((params) =>
      jsonResponse(leadPage(params.get("source") === "yard_sign" ? [] : [dana])),
    );
    const { router } = await openList(
      `/leads?source=yard_sign&status=${encodeURIComponent('["won"]')}&sort=estimated_value`,
    );
    expect(await screen.findByText("No leads match these filters")).toBeInTheDocument();
    expect(screen.queryByText("No leads yet")).not.toBeInTheDocument();
    const empty = screen.getByText("No leads match these filters").parentElement as HTMLElement;
    await userEvent.click(within(empty).getByRole("button", { name: "Clear filters" }));
    expect(await screen.findAllByRole("link", { name: "Dana kitchen" })).not.toHaveLength(0);
    // Filters are gone; the chosen sort stays.
    expect(router.state.location.search).toEqual({ sort: "estimated_value" });
    const params = lastListCall(api);
    expect(params.get("source")).toBeNull();
    expect(params.getAll("status")).toEqual([]);
  });
});

describe("Possible spam (S1-007, carried from the S1-006 review)", () => {
  it("leaves spam out by default and shows only spam with the Owner/PM checkbox and a badge", async () => {
    const flagged = makeLeadItem({
      id: "0198f0a0-0000-7000-8000-00000000d003",
      title: "Bot inquiry",
      possible_spam: true,
      primary_contact: null,
    });
    const api = stubList((params) =>
      jsonResponse(leadPage(params.get("possible_spam") === "true" ? [flagged] : [dana])),
    );
    const { router } = await openList();
    expect(await screen.findAllByRole("link", { name: "Dana kitchen" })).not.toHaveLength(0);
    expect(lastListCall(api).get("possible_spam")).toBeNull();
    expect(screen.queryByText("Possible spam")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("checkbox", { name: "Show possible spam only" }));
    expect(await screen.findAllByRole("link", { name: "Bot inquiry" })).not.toHaveLength(0);
    expect(lastListCall(api).get("possible_spam")).toBe("true");
    expect(router.state.location.search).toEqual({ spam: true });
    expect((await screen.findAllByText("Possible spam")).length).toBeGreaterThan(0);
  });
});

describe("Leads view preference (S1-004 AC6 groundwork)", () => {
  const key = leadsPrefsKey(testMe.user.id, orgA.id);

  it("goes to the remembered board unless the List tab was chosen", async () => {
    stubList(() => jsonResponse(leadPage([dana])));
    setLeadsPrefs(testMe.user.id, orgA.id, { view: "board" });
    const { router } = renderRoute("/leads", signedInAs("owner"));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Lead board" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/leads/board");

    await userEvent.click(screen.getByRole("link", { name: "List" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Leads" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/leads");
    await waitFor(() => {
      expect(getLeadsPrefs(testMe.user.id, orgA.id)?.view).toBe("list");
    });
  });

  it("applies the remembered filters when the URL has none, and remembers new ones", async () => {
    const api = stubList(() => jsonResponse(leadPage([dana])));
    setLeadsPrefs(testMe.user.id, orgA.id, {
      view: "list",
      source: "referral",
      salespersonId: sam.id,
    });
    const { router } = await openList();
    await screen.findAllByRole("link", { name: "Dana kitchen" });
    expect(router.state.location.search).toMatchObject({
      source: "referral",
      salespersonId: sam.id,
    });
    // The unfiltered list is never requested first.
    expect(listCalls(api).every((p) => p.get("source") === "referral")).toBe(true);

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Project type" }), "bath");
    await waitFor(() => {
      expect(JSON.parse(globalThis.localStorage.getItem(key) ?? "{}")).toEqual({
        view: "list",
        source: "referral",
        salespersonId: sam.id,
        projectType: "bath",
      });
    });
  });

  it("ignores unreadable stored preferences", async () => {
    stubList(() => jsonResponse(leadPage([dana])));
    globalThis.localStorage.setItem(key, "{not json");
    await openList();
    expect(await screen.findAllByRole("link", { name: "Dana kitchen" })).not.toHaveLength(0);
  });
});

describe("Leads area tabs and placeholders (S1-003 slots)", () => {
  it.each([["/leads/board", "Lead board"]])(
    "%s shows its placeholder under the Leads tabs",
    async (path, heading) => {
      stubApi({});
      renderRoute(path, signedInAs("project_manager"));
      expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
      expect(screen.getByText("Coming soon in this sprint")).toBeInTheDocument();
      const tabs = screen.getByRole("navigation", { name: "Leads sections" });
      for (const name of ["List", "Board", "Follow-ups", "Website form"]) {
        expect(within(tabs).getByRole("link", { name })).toHaveClass("min-h-11");
      }
      expect(within(tabs).getByRole("link", { name: "List" })).toHaveAttribute(
        "href",
        "/leads?view=list",
      );
    },
  );
});

describe("Leads permissions (S1-003 AC8)", () => {
  it.each([
    "/leads",
    "/leads/new",
    "/leads/0198f0a0-0000-7000-8000-00000000d001",
    "/leads/0198f0a0-0000-7000-8000-00000000d001/edit",
    "/leads/board",
    "/leads/follow-ups",
    "/leads/website-form",
  ])(
    "Office and Field opening %s see the not-allowed screen and make no leads request",
    async (path) => {
      for (const role of ["office", "field"] as const) {
        const api = stubApi({});
        const { unmount } = renderRoute(path, signedInAs(role));
        expect(
          await screen.findByRole("heading", { name: "You don't have access to this page" }),
        ).toBeInTheDocument();
        expect(api.calls.filter((c) => c.key.includes("/api/v1/leads"))).toHaveLength(0);
        unmount();
      }
    },
  );

  it("Project Manager can open the list", async () => {
    stubList(() => jsonResponse(leadPage([dana])));
    await openList("/leads", "project_manager");
    expect(await screen.findAllByRole("link", { name: "Dana kitchen" })).not.toHaveLength(0);
  });
});

it("a server error is an error, never an empty list", async () => {
  stubApi({
    [LEADS]: () => errorResponse(500, "internal_error", "boom"),
    [TEAM]: () => jsonResponse(team),
  });
  await openList();
  expect(await screen.findByText("We couldn't load your leads.")).toBeInTheDocument();
  expect(screen.queryByText("No leads yet")).not.toBeInTheDocument();
});

describe("Possible spam to review (S1-007 review A1, Not spam)", () => {
  const flagged = makeLeadItem({
    id: "0198f0a0-0000-7000-8000-00000000d003",
    title: "Bot inquiry",
    possible_spam: true,
    primary_contact: null,
  });

  it("hints how many wait, opens the spam list, and Not spam moves a lead out of it", async () => {
    const notSpam = `POST /api/v1/leads/${flagged.id}/not-spam`;
    let moved = false;
    const api = stubApi({
      [LEADS]: (request) => {
        const params = new URL(request.url).searchParams;
        if (params.get("possible_spam") === "true") {
          return jsonResponse(leadPage(moved ? [] : [flagged], { total_count: moved ? 0 : 3 }));
        }
        return jsonResponse(leadPage([dana]));
      },
      [TEAM]: () => jsonResponse(team),
      [notSpam]: () => {
        moved = true;
        return jsonResponse(makeLead({ id: flagged.id, title: flagged.title }));
      },
    });
    const success = vi.spyOn(toast, "success");
    const { router } = await openList();
    const hint = await screen.findByRole("button", { name: "3 possible spam leads to review" });
    await userEvent.click(hint);
    expect(router.state.location.search).toEqual({ spam: true });
    expect(await screen.findAllByRole("link", { name: "Bot inquiry" })).not.toHaveLength(0);
    // The hint is for the pipeline view; it goes away on the spam list itself.
    expect(screen.queryByRole("button", { name: /possible spam leads? to review/ })).toBeNull();

    const [button] = await screen.findAllByRole("button", { name: "Not spam: Bot inquiry" });
    await userEvent.click(button as HTMLElement);
    await waitFor(() => {
      expect(api.count(notSpam)).toBe(1);
    });
    await waitFor(() => {
      expect(screen.queryByRole("link", { name: "Bot inquiry" })).toBeNull();
    });
    expect(success).toHaveBeenCalledWith("Moved to your pipeline as a new lead.");
  });

  it("shows no hint when nothing waits", async () => {
    stubList((params) =>
      jsonResponse(
        params.get("possible_spam") === "true"
          ? leadPage([], { total_count: 0 })
          : leadPage([dana]),
      ),
    );
    await openList();
    expect(await screen.findAllByRole("link", { name: "Dana kitchen" })).not.toHaveLength(0);
    expect(screen.queryByRole("button", { name: /possible spam/ })).toBeNull();
  });
});
