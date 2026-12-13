import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { NAV_ITEMS } from "@/app/nav";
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

const MAIN = ["Dashboard", "Leads", "Contacts", "Projects", "Estimates", "Catalog"];

/** The main-area entries (the first list) of a navigation landmark, in order. */
function mainEntries(nav: HTMLElement): string[] {
  const firstList = within(nav).getAllByRole("list")[0];
  if (!firstList) throw new Error("navigation has no list");
  return within(firstList)
    .getAllByRole("link")
    .map((link) => link.textContent);
}

describe("NavLinks by role (S1-001 AC1)", () => {
  it.each([
    ["owner", MAIN],
    ["project_manager", MAIN],
    ["office", ["Dashboard", "Contacts", "Projects", "Estimates", "Catalog"]],
    ["field", ["Dashboard", "Projects"]],
  ] satisfies [BuilderRole, string[]][])("%s sees %j", async (role, expected) => {
    renderRoute("/", signedInAs(role));
    const nav = await screen.findByRole("navigation", { name: "Main navigation" });
    expect(mainEntries(nav)).toEqual(expected);
  });

  it("lists the six areas in order with their addresses", () => {
    expect(NAV_ITEMS.map((item) => [item.label, item.to])).toEqual([
      ["Dashboard", "/"],
      ["Leads", "/leads"],
      ["Contacts", "/contacts"],
      ["Projects", "/projects"],
      ["Estimates", "/estimates"],
      ["Catalog", "/catalog"],
    ]);
  });

  it("shows Projects to a role with only projects.view_assigned", async () => {
    const options = signedInAs("field");
    renderRoute("/", {
      ...options,
      currentOrgs: options.currentOrgs.map((org) => ({
        ...org,
        permissions: ["app.access", "projects.view_assigned"],
      })),
    });
    const nav = await screen.findByRole("navigation", { name: "Main navigation" });
    expect(mainEntries(nav)).toEqual(["Dashboard", "Projects"]);
  });

  it("links every role to Company settings", async () => {
    renderRoute("/", signedInAs("field"));
    const nav = await screen.findByRole("navigation", { name: "Main navigation" });
    expect(within(nav).getByRole("link", { name: "Company" })).toHaveAttribute(
      "href",
      "/settings/company",
    );
  });

  it("marks the current area as active", async () => {
    renderRoute("/projects", signedInAs("owner"));
    const nav = await screen.findByRole("navigation", { name: "Main navigation" });
    expect(within(nav).getByRole("link", { name: "Projects" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("link", { name: "Dashboard" })).not.toHaveAttribute(
      "aria-current",
    );
  });
});

describe("NavLinks on mobile (S1-001 AC8)", () => {
  it("the mobile sheet has the same entries, each at least 44 px tall", async () => {
    const user = userEvent.setup();
    renderRoute("/", signedInAs("office"));
    await user.click(await screen.findByRole("button", { name: "Open menu" }));
    const dialog = await screen.findByRole("dialog");
    const nav = within(dialog).getByRole("navigation", { name: "Mobile navigation" });
    expect(mainEntries(nav)).toEqual(["Dashboard", "Contacts", "Projects", "Estimates", "Catalog"]);
    for (const link of within(nav).getAllByRole("link")) {
      expect(link).toHaveClass("min-h-11");
    }
  });

  it("navigates from the sheet and closes it", async () => {
    const user = userEvent.setup();
    const { router } = renderRoute("/", signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "Open menu" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("link", { name: "Leads" }));
    expect(await screen.findByRole("heading", { name: "Leads" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/leads");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
