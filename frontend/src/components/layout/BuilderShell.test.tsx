import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { jsonResponse, renderRoute, testCurrentOrg, testMe, testOrgId } from "@/test/render";

describe("BuilderShell (AC9)", () => {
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

  it("opens the nav sheet from an accessibly named menu button", async () => {
    const user = userEvent.setup();
    renderRoute("/");
    await user.click(await screen.findByRole("button", { name: "Open menu" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("link", { name: "Dashboard" })).toBeInTheDocument();
  });

  it("closes the sheet after navigating", async () => {
    const user = userEvent.setup();
    renderRoute("/");
    await user.click(await screen.findByRole("button", { name: "Open menu" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("link", { name: "Client portal (preview)" }));
    expect(await screen.findByRole("heading", { name: "Client portal home" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("has a disabled search input in the top bar", async () => {
    renderRoute("/");
    expect(await screen.findByLabelText("Search (coming soon)")).toBeDisabled();
  });

  it("uses 44px tap targets for Button and Input", () => {
    render(
      <>
        <Button>Default</Button>
        <Button size="icon" aria-label="Icon" />
        <Input aria-label="Field" />
      </>,
    );
    expect(screen.getByRole("button", { name: "Default" })).toHaveClass("h-11");
    expect(screen.getByRole("button", { name: "Icon" })).toHaveClass("size-11");
    expect(screen.getByLabelText("Field")).toHaveClass("h-11");
  });
});

describe("BuilderShell organization (S0-007 AC10)", () => {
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

  it("shows the organization name and the user's role in the top bar", async () => {
    renderRoute("/");
    const header = within(await screen.findByRole("banner"));
    expect(await header.findByText(testCurrentOrg.name)).toBeInTheDocument();
    expect(header.getByText("Owner")).toBeInTheDocument();
  });

  it.each([
    ["project_manager", "Project Manager"],
    ["field", "Field"],
    ["office", "Office"],
  ] as const)("labels the %s role as %s", async (role, label) => {
    renderRoute("/", {
      me: {
        ...testMe,
        memberships: [{ organization_id: testOrgId, organization_name: "Ada Builds", role }],
      },
      currentOrgs: [{ ...testCurrentOrg, role }],
    });
    const header = within(await screen.findByRole("banner"));
    expect(await header.findByText(label)).toBeInTheDocument();
  });
});
