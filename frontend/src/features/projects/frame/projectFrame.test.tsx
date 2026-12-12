import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { PROJECT_TABS } from "./projectTabs";

const projectId = "0198f0a0-0000-7000-8000-00000000f001";

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        jsonResponse({ status: "ok", version: "1", commit: null, database: true }),
      ),
  );
});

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
    renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    expect(await screen.findByRole("heading", { level: 1, name: "Project" })).toBeInTheDocument();
    const { nav, overview, files } = tabs();
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Overview", "Files"]);
    expect(overview).toHaveAttribute("aria-current", "page");
    expect(overview).toHaveAttribute("href", `/projects/${projectId}`);
    expect(files).not.toHaveAttribute("aria-current");
    expect(files).toHaveAttribute("href", `/projects/${projectId}/files`);
    expect(screen.getByRole("heading", { level: 2, name: "Overview" })).toBeInTheDocument();
    expect(screen.getByText("Coming soon in this sprint")).toBeInTheDocument();
  });

  it("/projects/<id>/files shows the Files placeholder with Files active", async () => {
    renderRoute(`/projects/${projectId}/files`, signedInAs("field"));
    expect(await screen.findByRole("heading", { level: 2, name: "Files" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 2, name: "Overview" })).not.toBeInTheDocument();
    const { overview, files } = tabs();
    expect(files).toHaveAttribute("aria-current", "page");
    expect(overview).not.toHaveAttribute("aria-current");
  });

  it("switches tabs inside the frame", async () => {
    const user = userEvent.setup();
    const { router } = renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    await screen.findByRole("heading", { level: 2, name: "Overview" });
    await user.click(tabs().files);
    expect(await screen.findByRole("heading", { level: 2, name: "Files" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/projects/${projectId}/files`);
    expect(screen.getByRole("heading", { level: 1, name: "Project" })).toBeInTheDocument();
  });

  it("tab links are 44 px tall and only the tab row scrolls sideways (AC8)", async () => {
    renderRoute(`/projects/${projectId}`, signedInAs("owner"));
    await screen.findByRole("heading", { level: 1, name: "Project" });
    const { nav, overview, files } = tabs();
    expect(overview).toHaveClass("min-h-11");
    expect(files).toHaveClass("min-h-11");
    expect(within(nav).getByRole("list")).toHaveClass("overflow-x-auto");
  });

  it("defines Overview (exact) then Files", () => {
    expect(PROJECT_TABS).toEqual([
      { label: "Overview", to: "/projects/$projectId", exact: true },
      { label: "Files", to: "/projects/$projectId/files" },
    ]);
  });
});
