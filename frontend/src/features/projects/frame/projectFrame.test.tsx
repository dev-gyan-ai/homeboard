import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { makeOverview, makeProject, projectId, withoutMoney } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import { PROJECT_TABS } from "./projectTabs";

const GET = `GET /api/v1/projects/${projectId}`;

function stubProject(project = makeProject()) {
  return stubApi({
    [GET]: () => jsonResponse(project),
    [`${GET}/overview`]: () => jsonResponse(makeOverview(project)),
    // S1-011: the Files tab lists the project's files.
    [`${GET}/files`]: () => jsonResponse({ items: [], next_cursor: null }),
    [`${GET}/estimates`]: () => jsonResponse([]),
  });
}

function tabs() {
  const nav = screen.getByRole("navigation", { name: "Project sections" });
  return {
    nav,
    overview: within(nav).getByRole("link", { name: "Overview" }),
    files: within(nav).getByRole("link", { name: "Files" }),
  };
}

describe("project-detail frame (S1-001 AC3)", () => {
  it("/projects/<id> shows the Overview and Files tabs with Overview active", async () => {
    stubProject();
    renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Oak Street kitchen" }),
    ).toBeInTheDocument();
    const { nav, overview, files } = tabs();
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Overview", "Files", "Estimate"]);
    expect(overview).toHaveAttribute("aria-current", "page");
    expect(overview).toHaveAttribute("href", `/projects/${projectId}`);
    expect(files).not.toHaveAttribute("aria-current");
    expect(files).toHaveAttribute("href", `/projects/${projectId}/files`);
    expect(await screen.findByRole("heading", { level: 2, name: "Overview" })).toBeInTheDocument();
  });

  it("/projects/<id>/files shows the Files tab with Files active", async () => {
    stubProject(withoutMoney(makeProject()));
    renderRoute(`/projects/${projectId}/files`, signedInAs("field"));
    expect(await screen.findByRole("heading", { level: 2, name: "Files" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 2, name: "Overview" })).not.toBeInTheDocument();
    const { overview, files } = tabs();
    expect(files).toHaveAttribute("aria-current", "page");
    expect(overview).not.toHaveAttribute("aria-current");
  });

  it("switches tabs inside the frame", async () => {
    stubProject();
    const user = userEvent.setup();
    const { router } = renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    await screen.findByRole("heading", { level: 2, name: "Overview" });
    await user.click(tabs().files);
    expect(await screen.findByRole("heading", { level: 2, name: "Files" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/projects/${projectId}/files`);
    expect(
      screen.getByRole("heading", { level: 1, name: "Oak Street kitchen" }),
    ).toBeInTheDocument();
  });

  it("tab links are 44 px tall and only the tab row scrolls sideways (AC8)", async () => {
    stubProject();
    renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    await screen.findByRole("heading", { level: 1, name: "Oak Street kitchen" });
    const { nav, overview, files } = tabs();
    expect(overview).toHaveClass("min-h-11");
    expect(files).toHaveClass("min-h-11");
    expect(within(nav).getByRole("list")).toHaveClass("overflow-x-auto");
  });

  it("Owner sees Overview, Files, Estimate in order; Field sees Overview and Files (S2-001 AC3)", async () => {
    stubProject();
    const first = renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    await screen.findByRole("heading", { level: 1, name: "Oak Street kitchen" });
    const names = () =>
      within(tabs().nav)
        .getAllByRole("link")
        .map((link) => link.textContent);
    expect(names()).toEqual(["Overview", "Files", "Estimate"]);
    first.unmount();
    renderRoute(`/projects/${projectId}`, signedInAs("field"));
    await screen.findByRole("heading", { level: 1, name: "Oak Street kitchen" });
    expect(names()).toEqual(["Overview", "Files"]);
  });

  it("the Estimate tab lists estimates; Field opening it directly is not allowed (S2-001 AC3)", async () => {
    stubProject();
    const first = renderRoute(`/projects/${projectId}/estimate`, signedInAs("project_manager"));
    expect(await screen.findByText("No estimates yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Estimate" })).toHaveAttribute("aria-current", "page");
    first.unmount();
    renderRoute(`/projects/${projectId}/estimate`, signedInAs("field"));
    expect(
      await screen.findByRole("heading", { name: "You don't have access to this page" }),
    ).toBeInTheDocument();
  });

  it("a tab without anyOf is always shown (S2-001 AC3)", () => {
    expect(PROJECT_TABS.filter((tab) => !tab.anyOf).map((tab) => tab.label)).toEqual([
      "Overview",
      "Files",
    ]);
  });

  it("defines Overview (exact), Files, then Estimate (S2-001 AC3)", () => {
    expect(PROJECT_TABS).toEqual([
      { label: "Overview", to: "/projects/$projectId", exact: true },
      { label: "Files", to: "/projects/$projectId/files" },
      {
        label: "Estimate",
        to: "/projects/$projectId/estimate",
        anyOf: ["estimates.manage", "financials.view"],
      },
    ]);
  });
});

describe("project header (S1-008)", () => {
  it("shows the name, number and status", async () => {
    stubProject(makeProject({ status: "warranty" }));
    renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    const heading = await screen.findByRole("heading", { level: 1, name: "Oak Street kitchen" });
    const header = heading.parentElement;
    if (!header) throw new Error("no header");
    expect(within(header).getByText("P-0001")).toBeInTheDocument();
    expect(within(header).getByText("Warranty")).toBeInTheDocument();
  });

  it("a project the user can't see (404) says Project not found with a way back (AC8)", async () => {
    stubApi({ [GET]: () => errorResponse(404, "not_found", "Not found") });
    renderRoute(`/projects/${projectId}`, signedInAs("field"));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Project not found" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to projects" })).toHaveAttribute(
      "href",
      "/projects",
    );
    expect(screen.queryByRole("heading", { level: 2, name: "Overview" })).not.toBeInTheDocument();
  });

  it("other errors (an empty-body 502) offer Try again", async () => {
    const user = userEvent.setup();
    let fail = true;
    stubApi({
      [GET]: () => (fail ? new Response(null, { status: 502 }) : jsonResponse(makeProject())),
    });
    renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    expect(await screen.findByText("We couldn't load this project.")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Oak Street kitchen" }),
    ).toBeInTheDocument();
  });
});
