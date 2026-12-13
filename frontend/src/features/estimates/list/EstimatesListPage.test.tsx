import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { parseEstimatesSearch, toEstimatesSearch } from "./filters";
import { LIST, makeListItem, makeListPage } from "./testData";

const PROJECT_ID = "0198f0a0-0000-7000-8000-00000000f001";

function lastQuery(calls: { key: string; request: Request }[]): URLSearchParams {
  const call = calls.filter((c) => c.key === LIST).at(-1);
  if (!call) throw new Error("no list call");
  return new URL(call.request.url).searchParams;
}

describe("Estimates list (S2-013)", () => {
  it("AC1/AC2: shows name, owner link, version, status, total, updated and the accepted total", async () => {
    stubApi({
      [LIST]: () =>
        jsonResponse(
          makeListPage(
            [
              makeListItem({ grand_total: "12345.5", status: "sent", version: 2 }),
              makeListItem({
                id: "0198f0a0-0000-7000-8000-00000000e502",
                name: "Deck",
                owner: { type: "project", id: PROJECT_ID, name: "Oak Street", archived: false },
              }),
            ],
            { accepted_total: "0.30", total_count: 2 },
          ),
        ),
    });
    renderRoute("/estimates", signedInAs("owner"));
    const table = await screen.findByRole("table", { name: "Estimates table" });
    const kitchen = within(table).getByRole("link", { name: "Kitchen" });
    expect(kitchen).toHaveAttribute("href", "/estimates/0198f0a0-0000-7000-8000-00000000e501");
    expect(within(table).getByRole("link", { name: "Dana kitchen" })).toHaveAttribute(
      "href",
      "/leads/0198f0a0-0000-7000-8000-00000000d001",
    );
    expect(within(table).getByRole("link", { name: "Oak Street" })).toHaveAttribute(
      "href",
      `/projects/${PROJECT_ID}`,
    );
    expect(within(table).getByText("v2")).toBeInTheDocument();
    expect(within(table).getByText("Sent")).toBeInTheDocument();
    expect(within(table).getByText("$12,345.50")).toBeInTheDocument();
    expect(within(table).getAllByText(/Dec 12, 2026/)).toHaveLength(2);
    expect(screen.getByText(/Total of accepted estimates/)).toHaveTextContent("$0.30");
  });

  it("AC2: sends the default statuses and applies filters, search and sort to the request", async () => {
    const api = stubApi({ [LIST]: () => jsonResponse(makeListPage([makeListItem()])) });
    const user = userEvent.setup();
    renderRoute("/estimates", signedInAs("owner"));
    await screen.findByRole("table", { name: "Estimates table" });
    expect(lastQuery(api.calls).getAll("status")).toEqual(["draft", "sent", "accepted"]);

    await user.click(screen.getByRole("checkbox", { name: "Superseded" }));
    await waitFor(() => {
      expect(lastQuery(api.calls).getAll("status")).toEqual([
        "draft",
        "sent",
        "accepted",
        "superseded",
      ]);
    });
    await user.selectOptions(screen.getByLabelText("Belongs to"), "project");
    await waitFor(() => {
      expect(lastQuery(api.calls).get("owner_type")).toBe("project");
    });
    await user.selectOptions(screen.getByLabelText("Sort by"), "grand_total:desc");
    await waitFor(() => {
      expect(lastQuery(api.calls).get("sort")).toBe("grand_total");
    });
    expect(lastQuery(api.calls).get("order")).toBe("desc");
    await user.type(screen.getByLabelText("Search estimates"), "oak");
    await waitFor(() => {
      expect(lastQuery(api.calls).get("q")).toBe("oak");
    });
  });

  it("keeps at least one status selected", async () => {
    stubApi({ [LIST]: () => jsonResponse(makeListPage([makeListItem()])) });
    const user = userEvent.setup();
    renderRoute("/estimates?status=draft", signedInAs("owner"));
    await screen.findByRole("table", { name: "Estimates table" });
    await user.click(screen.getByRole("checkbox", { name: "Draft" }));
    expect(screen.getByRole("checkbox", { name: "Draft" })).toBeChecked();
  });

  it("AC1: Load more fetches the next page with the cursor", async () => {
    const api = stubApi({
      [LIST]: (request) =>
        new URL(request.url).searchParams.get("cursor")
          ? jsonResponse(
              makeListPage([
                makeListItem({ id: "0198f0a0-0000-7000-8000-00000000e503", name: "Bath" }),
              ]),
            )
          : jsonResponse(makeListPage([makeListItem()], { next_cursor: "abc", total_count: 2 })),
    });
    const user = userEvent.setup();
    renderRoute("/estimates", signedInAs("owner"));
    await screen.findByRole("table", { name: "Estimates table" });
    await user.click(screen.getByRole("button", { name: "Load more" }));
    expect((await screen.findAllByRole("link", { name: "Bath" })).length).toBeGreaterThan(0);
    expect(lastQuery(api.calls).get("cursor")).toBe("abc");
  });

  it("AC4: New estimate is offered to Owner and Project Manager but not Office", async () => {
    stubApi({ [LIST]: () => jsonResponse(makeListPage([makeListItem()])) });
    const first = renderRoute("/estimates", signedInAs("project_manager"));
    await screen.findByRole("table", { name: "Estimates table" });
    expect(screen.getByRole("button", { name: "New estimate" })).toBeInTheDocument();
    first.unmount();
    renderRoute("/estimates", signedInAs("office"));
    await screen.findByRole("table", { name: "Estimates table" });
    expect(screen.queryByRole("button", { name: "New estimate" })).not.toBeInTheDocument();
  });

  it("AC6: mobile cards, filter toggle with aria-expanded, 44 px targets", async () => {
    stubApi({ [LIST]: () => jsonResponse(makeListPage([makeListItem({ status: "accepted" })])) });
    const user = userEvent.setup();
    renderRoute("/estimates", signedInAs("owner"));
    const cards = await screen.findByRole("list", { name: "Estimates" });
    const card = within(cards).getByRole("listitem");
    expect(within(card).getByRole("link", { name: "Kitchen" })).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Dana kitchen" })).toHaveClass("min-h-11");
    expect(within(card).getByText("Accepted")).toBeInTheDocument();
    expect(within(card).getByText("$1,000.00")).toBeInTheDocument();
    expect(cards).toHaveClass("md:hidden");
    const toggle = screen.getByRole("button", { name: "Filters" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });

  it("AC7: an archived owner is marked '(archived)'", async () => {
    stubApi({
      [LIST]: () =>
        jsonResponse(
          makeListPage([
            makeListItem({
              owner: {
                type: "lead",
                id: "0198f0a0-0000-7000-8000-00000000d001",
                name: "Old lead",
                archived: true,
              },
            }),
          ]),
        ),
    });
    renderRoute("/estimates", signedInAs("owner"));
    const table = await screen.findByRole("table", { name: "Estimates table" });
    expect(within(table).getByRole("link", { name: /Old lead.*\(archived\)/ })).toBeInTheDocument();
  });

  it("AC7: no estimates shows 'No estimates yet' with New estimate for Owner, not Office", async () => {
    stubApi({ [LIST]: () => jsonResponse(makeListPage([])) });
    const first = renderRoute("/estimates", signedInAs("owner"));
    expect(await screen.findByText("No estimates yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New estimate" })).toBeInTheDocument();
    first.unmount();
    renderRoute("/estimates", signedInAs("office"));
    expect(await screen.findByText("No estimates yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New estimate" })).not.toBeInTheDocument();
  });

  it("AC7: filters with no match show 'No estimates match' and Clear filters resets the URL", async () => {
    stubApi({ [LIST]: () => jsonResponse(makeListPage([])) });
    const user = userEvent.setup();
    const { router } = renderRoute("/estimates?owner=project&q=zzz", signedInAs("owner"));
    expect(await screen.findByText("No estimates match")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    await waitFor(() => {
      expect(router.state.location.search).toEqual({});
    });
    expect(await screen.findByText("No estimates yet")).toBeInTheDocument();
  });

  it("keeps New estimate visible when filters match nothing (review A5)", async () => {
    stubApi({ [LIST]: () => jsonResponse(makeListPage([])) });
    renderRoute("/estimates?q=zzz", signedInAs("owner"));
    expect(await screen.findByText("No estimates match")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New estimate" })).toBeInTheDocument();
  });

  it("a user without financials.view gets the not-allowed screen and no list request (review A3)", async () => {
    const api = stubApi({ [LIST]: () => jsonResponse(makeListPage([])) });
    const me = signedInAs("owner");
    const org = me.currentOrgs[0];
    if (!org) throw new Error("no org");
    renderRoute("/estimates", {
      ...me,
      currentOrgs: [{ ...org, permissions: ["estimates.manage"] }],
    });
    expect(
      await screen.findByRole("heading", { name: "You don't have access to this page" }),
    ).toBeInTheDocument();
    expect(api.count(LIST)).toBe(0);
  });

  it("a failed load shows an error with Try again", async () => {
    let fail = true;
    stubApi({
      [LIST]: () =>
        fail
          ? errorResponse(500, "server_error", "boom")
          : jsonResponse(makeListPage([makeListItem()])),
    });
    const user = userEvent.setup();
    renderRoute("/estimates", signedInAs("owner"));
    expect(await screen.findByText("We couldn't load the estimates.")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("table", { name: "Estimates table" })).toBeInTheDocument();
  });
});

describe("estimates URL filters", () => {
  it("ignores invalid values and round-trips non-defaults", () => {
    expect(
      parseEstimatesSearch({ status: ["bogus"], owner: "x", sort: "nope", q: "a\u0000b" }),
    ).toEqual({
      statuses: ["draft", "sent", "accepted"],
      ownerType: "",
      q: "",
      sort: "updated_at",
      order: "desc",
    });
    const filters = parseEstimatesSearch({
      status: ["superseded", "draft"],
      owner: "lead",
      sort: "name",
      order: "asc",
      q: " x ",
    });
    expect(filters.statuses).toEqual(["draft", "superseded"]);
    expect(toEstimatesSearch(filters)).toEqual({
      status: ["draft", "superseded"],
      owner: "lead",
      q: "x",
      sort: "name",
      order: "asc",
    });
    expect(toEstimatesSearch(parseEstimatesSearch({}))).toEqual({});
  });
});

describe("estimates URL search text (review A2)", () => {
  it("rejects bidi control characters", () => {
    expect(parseEstimatesSearch({ q: "a‮b" }).q).toBe("");
    expect(parseEstimatesSearch({ q: "a⁦b" }).q).toBe("");
    expect(parseEstimatesSearch({ q: "oak" }).q).toBe("oak");
  });
});
