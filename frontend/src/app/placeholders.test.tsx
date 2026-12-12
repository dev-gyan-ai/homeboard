import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { stubApi } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";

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

// setup.ts fails any test that logs console.error or console.warn, so each render below also
// proves "no console errors".
describe("placeholder screens (S1-001 AC2)", () => {
  it.each([
    ["/leads", "Leads"],
    ["/contacts", "Contacts"],
  ])("%s shows its heading and the coming-soon empty state", async (path, heading) => {
    renderRoute(path, signedInAs("owner"));
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
    expect(screen.getByText("Coming soon in this sprint")).toBeInTheDocument();
  });

  it.each([
    ["field", "/leads"],
    ["field", "/contacts"],
    ["office", "/leads"],
  ] satisfies [BuilderRole, string][])(
    "%s opening %s directly sees the not-allowed screen",
    async (role, path) => {
      renderRoute(path, signedInAs(role));
      expect(
        await screen.findByRole("heading", { name: "You don't have access to this page" }),
      ).toBeInTheDocument();
      expect(screen.queryByText("Coming soon in this sprint")).not.toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Go to the dashboard" })).toHaveAttribute(
        "href",
        "/",
      );
    },
  );

  it("a role without any project permission can't open projects", async () => {
    const options = signedInAs("field");
    renderRoute("/projects/0198f0a0-0000-7000-8000-00000000f001", {
      ...options,
      currentOrgs: options.currentOrgs.map((org) => ({ ...org, permissions: ["app.access"] })),
    });
    expect(
      await screen.findByRole("heading", { name: "You don't have access to this page" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Project sections" })).not.toBeInTheDocument();
  });

  it("Field (projects.view_assigned) can open the projects list (S1-008)", async () => {
    stubApi({ "GET /api/v1/projects": () => jsonResponse({ items: [], next_cursor: null }) });
    renderRoute("/projects", signedInAs("field"));
    expect(await screen.findByRole("heading", { level: 1, name: "Projects" })).toBeInTheDocument();
  });
});

describe("shared list pieces (S1-001)", () => {
  it("EmptyState shows its title, text and action", () => {
    render(
      <EmptyState title="No leads yet" action={<button type="button">Add a lead</button>}>
        Leads you add show up here.
      </EmptyState>,
    );
    expect(screen.getByText("No leads yet")).toBeInTheDocument();
    expect(screen.getByText("Leads you add show up here.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add a lead" })).toBeInTheDocument();
  });

  it("LoadMoreButton loads the next page, shows progress, and hides on the last page", async () => {
    const user = userEvent.setup();
    const onLoadMore = vi.fn();
    const { rerender } = render(
      <LoadMoreButton hasNextPage isFetchingNextPage={false} onLoadMore={onLoadMore} />,
    );
    await user.click(screen.getByRole("button", { name: "Load more" }));
    expect(onLoadMore).toHaveBeenCalledTimes(1);

    rerender(<LoadMoreButton hasNextPage isFetchingNextPage onLoadMore={onLoadMore} />);
    expect(screen.getByRole("button", { name: "Loading…" })).toBeDisabled();

    rerender(
      <LoadMoreButton hasNextPage={false} isFetchingNextPage={false} onLoadMore={onLoadMore} />,
    );
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
