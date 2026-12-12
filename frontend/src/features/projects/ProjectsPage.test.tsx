import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { errorResponse, stubApi, type Handler } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { makeProject, setViewport, withoutMoney } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import type { Project } from "./options";

const LIST = "GET /api/v1/projects";

const oak = makeProject();
const elm = makeProject({
  id: "0198f0a0-0000-7000-8000-00000000f002",
  number: "P-0002",
  name: "Elm Street bath",
  address: { street: null, city: null, state: null, postal_code: null },
  contract_type: null,
  contract_value: null,
  status: "in_progress",
  people: { team: [], client_names: [] },
});

function page(items: Project[], nextCursor: string | null = null) {
  return jsonResponse({ items, next_cursor: nextCursor });
}

function listUrls(stub: ReturnType<typeof stubApi>): URL[] {
  return stub.calls.filter((c) => c.key === LIST).map((c) => new URL(c.request.url));
}

function lastListUrl(stub: ReturnType<typeof stubApi>): URL {
  const urls = listUrls(stub);
  const last = urls.at(-1);
  if (!last) throw new Error("no list request");
  return last;
}

function openPage(role: BuilderRole, list: Handler, path = "/projects") {
  const stub = stubApi({ [LIST]: list });
  const view = renderRoute(path, signedInAs(role));
  return { stub, ...view };
}

describe("projects list (AC5)", () => {
  it("shows name, number, address with a maps link, status, contract value and team", async () => {
    setViewport("desktop");
    openPage("owner", () => page([oak, elm]));
    const table = await screen.findByRole("table");
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((th) => th.textContent),
    ).toEqual(["Name", "Number", "Address", "Status", "Contract value", "Team"]);
    const rows = within(table).getAllByRole("row");
    const oakRow = rows[1];
    if (!oakRow) throw new Error("missing row");
    expect(within(oakRow).getByRole("link", { name: "Oak Street kitchen" })).toHaveAttribute(
      "href",
      `/projects/${oak.id}`,
    );
    expect(within(oakRow).getByText("P-0001")).toBeInTheDocument();
    expect(within(oakRow).getByText("12 Oak St, Springfield, IL 62701")).toBeInTheDocument();
    const maps = within(oakRow).getByRole("link", { name: /Open in maps/ });
    expect(maps).toHaveAttribute(
      "href",
      "https://www.google.com/maps/search/?api=1&query=12%20Oak%20St%2C%20Springfield%2C%20IL%2062701",
    );
    expect(maps).toHaveAttribute("target", "_blank");
    expect(maps).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(oakRow).getByText("Pre-construction")).toBeInTheDocument();
    expect(within(oakRow).getByText("$125,000.50")).toBeInTheDocument();
    expect(within(oakRow).getByText("Ada Builder")).toBeInTheDocument();
    const elmRow = rows[2];
    if (!elmRow) throw new Error("missing row");
    expect(within(elmRow).getByText("No address")).toBeInTheDocument();
    expect(within(elmRow).queryByRole("link", { name: /Open in maps/ })).not.toBeInTheDocument();
    expect(within(elmRow).getByText("In progress")).toBeInTheDocument();
    expect(within(elmRow).getByText("—")).toBeInTheDocument();
  });

  it("asks for the server default (not Closed) first; Closed is off", async () => {
    const { stub } = openPage("owner", () => page([oak]));
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    const url = lastListUrl(stub);
    expect(url.searchParams.getAll("status")).toEqual([]);
    expect(url.searchParams.get("q")).toBeNull();
    expect(url.searchParams.get("limit")).toBe("25");
    const chips = screen.getByRole("group", { name: "Filter by status" });
    expect(within(chips).getByRole("button", { name: "Pre-construction" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(within(chips).getByRole("button", { name: "Closed" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("filters by status through the URL", async () => {
    const user = userEvent.setup();
    const { stub, router } = openPage("owner", () => page([oak]));
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    await user.click(screen.getByRole("button", { name: "Closed" }));
    await waitFor(() => {
      expect(lastListUrl(stub).searchParams.getAll("status")).toEqual([
        "pre_construction",
        "in_progress",
        "warranty",
        "closed",
      ]);
    });
    expect(router.state.location.search).toEqual({
      status: ["pre_construction", "in_progress", "warranty", "closed"],
    });
    expect(screen.getByRole("button", { name: "Closed" })).toHaveAttribute("aria-pressed", "true");

    // Back to the default: the status key leaves the URL (the default list is cached).
    await user.click(screen.getByRole("button", { name: "Closed" }));
    await waitFor(() => {
      expect(router.state.location.search).toEqual({});
    });
    expect(screen.getByRole("button", { name: "Closed" })).toHaveAttribute("aria-pressed", "false");
  });

  it("opens with the URL's filters and keeps the last chip on", async () => {
    const { stub } = openPage("owner", () => page([oak]), "/projects?status=%5B%22closed%22%5D");
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    expect(lastListUrl(stub).searchParams.getAll("status")).toEqual(["closed"]);
    expect(screen.getByRole("button", { name: "Closed" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Warranty" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
  });

  it("searches by name, number or address after a short pause", async () => {
    const user = userEvent.setup();
    const { stub, router } = openPage("owner", () => page([oak]));
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    await user.type(screen.getByRole("searchbox", { name: "Search projects" }), "  oak ");
    await waitFor(() => {
      expect(lastListUrl(stub).searchParams.get("q")).toBe("oak");
    });
    expect(router.state.location.search).toEqual({ q: "oak" });
    // Typing is debounced: no request per keystroke.
    expect(listUrls(stub).filter((u) => u.searchParams.has("q"))).toHaveLength(1);
  });

  it("loads more with the next cursor and appends the page", async () => {
    const user = userEvent.setup();
    const { stub } = openPage("owner", (request) =>
      new URL(request.url).searchParams.get("cursor") === "c2" ? page([elm]) : page([oak], "c2"),
    );
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    await user.click(screen.getByRole("button", { name: "Load more projects" }));
    expect(await screen.findByRole("link", { name: "Elm Street bath" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Oak Street kitchen" })).toBeInTheDocument();
    expect(lastListUrl(stub).searchParams.get("cursor")).toBe("c2");
    expect(screen.queryByRole("button", { name: "Load more projects" })).not.toBeInTheDocument();
  });

  it("keeps loaded projects when Load more fails", async () => {
    const user = userEvent.setup();
    openPage("owner", (request) =>
      new URL(request.url).searchParams.get("cursor")
        ? new Response(null, { status: 502 })
        : page([oak], "c2"),
    );
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    await user.click(screen.getByRole("button", { name: "Load more projects" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't load more projects.");
    expect(screen.getByRole("link", { name: "Oak Street kitchen" })).toBeInTheDocument();
  });

  it("shows a loading state, then an error with Try again (an empty-body 502 is an error)", async () => {
    const user = userEvent.setup();
    let fail = true;
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    openPage("owner", async () => {
      await gate;
      return fail ? new Response(null, { status: 502 }) : page([oak]);
    });
    expect(await screen.findByLabelText("Loading projects")).toBeInTheDocument();
    release();
    expect(await screen.findByText("We couldn't load your projects.")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: "Oak Street kitchen" })).toBeInTheDocument();
  });
});

describe("who sees what (AC8, AC9)", () => {
  it.each(["owner", "project_manager"] as const)("%s sees New project", async (role) => {
    openPage(role, () => page([oak]));
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    expect(screen.getByRole("button", { name: "New project" })).toBeInTheDocument();
  });

  it.each(["office", "field"] as const)("%s has no New project button", async (role) => {
    openPage(role, () => page([role === "field" ? withoutMoney(oak) : oak]));
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    expect(screen.queryByRole("button", { name: "New project" })).not.toBeInTheDocument();
  });

  it("Field never sees a contract value column or amount", async () => {
    setViewport("desktop");
    openPage("field", () => page([withoutMoney(oak)]));
    const table = await screen.findByRole("table");
    expect(within(table).queryByRole("columnheader", { name: "Contract value" })).toBeNull();
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("Field cards on a phone show no contract value either", async () => {
    setViewport("phone");
    openPage("field", () => page([withoutMoney(oak)]));
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    expect(screen.queryByText(/Contract value/)).not.toBeInTheDocument();
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("a money role shows a dash when one project's value key is absent", async () => {
    setViewport("desktop");
    openPage("owner", () => page([withoutMoney(oak)]));
    const table = await screen.findByRole("table");
    expect(within(table).getByText("—")).toBeInTheDocument();
  });
});

describe("mobile (AC12)", () => {
  it("shows cards instead of a table below md, with 44 px links", async () => {
    setViewport("phone");
    openPage("owner", () => page([oak, elm]));
    const list = await screen.findByRole("list", { name: "Projects" });
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    const cards = within(list).getAllByRole("listitem");
    expect(cards).toHaveLength(2);
    const first = cards[0];
    if (!first) throw new Error("missing card");
    expect(within(first).getByRole("link", { name: "Oak Street kitchen" })).toHaveClass("min-h-11");
    expect(within(first).getByRole("link", { name: /Open in maps/ })).toHaveClass("min-h-11");
    expect(within(first).getByText("$125,000.50")).toBeInTheDocument();
    expect(within(first).getByText("Pre-construction")).toBeInTheDocument();
  });

  it("falls back to cards when the browser has no matchMedia", async () => {
    vi.stubGlobal("matchMedia", undefined);
    openPage("owner", () => page([oak]));
    expect(await screen.findByRole("list", { name: "Projects" })).toBeInTheDocument();
  });
});

describe("empty states (AC13)", () => {
  const empty = () => page([]);

  it("an owner with no projects is invited to create the first one", async () => {
    const user = userEvent.setup();
    const { router } = openPage("owner", empty);
    expect(await screen.findByText("Create your first project")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(router.state.location.search).toEqual({ new: true });
    expect(await screen.findByRole("dialog", { name: "New project" })).toBeInTheDocument();
  });

  it("a Field user with no assignments is told so", async () => {
    openPage("field", empty);
    expect(
      await screen.findByText("You haven't been added to any projects yet."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Create your first project")).not.toBeInTheDocument();
  });

  it("Office (sees all, can't create) gets a neutral message", async () => {
    openPage("office", empty);
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create project" })).not.toBeInTheDocument();
  });

  it("when every project is closed, offers to show them instead", async () => {
    const user = userEvent.setup();
    const { stub, router } = openPage("owner", (request) =>
      new URL(request.url).searchParams.getAll("status").includes("closed")
        ? page([makeProject({ status: "closed" })])
        : page([]),
    );
    expect(await screen.findByText("No open projects")).toBeInTheDocument();
    expect(screen.queryByText("Create your first project")).not.toBeInTheDocument();
    const probe = listUrls(stub).find((u) => u.searchParams.has("status"));
    expect(probe?.searchParams.get("limit")).toBe("1");
    await user.click(screen.getByRole("button", { name: "Show closed projects" }));
    expect(router.state.location.search).toEqual({ status: ["closed"] });
    expect(await screen.findByRole("link", { name: "Oak Street kitchen" })).toBeInTheDocument();
  });

  it("a search with no matches offers to clear the filters", async () => {
    const user = userEvent.setup();
    const { router } = openPage("owner", empty, "/projects?q=zzz");
    expect(await screen.findByText("No projects match")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(router.state.location.search).toEqual({});
    expect(screen.getByRole("searchbox", { name: "Search projects" })).toHaveValue("");
  });
});

describe("create dialog from the URL (S1-014 link)", () => {
  it("?new=true opens the create dialog for a manager", async () => {
    openPage("owner", () => page([oak]), "/projects?new=true");
    expect(await screen.findByRole("dialog", { name: "New project" })).toBeInTheDocument();
  });

  it("?new=true does nothing for a role that can't create", async () => {
    openPage("office", () => page([oak]), "/projects?new=true");
    await screen.findByRole("link", { name: "Oak Street kitchen" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("a server error on the list never shows a success", async () => {
    openPage("owner", () => errorResponse(500, "internal_error", "boom"));
    expect(await screen.findByText("We couldn't load your projects.")).toBeInTheDocument();
    expect(screen.queryByText("boom")).not.toBeInTheDocument();
  });
});
