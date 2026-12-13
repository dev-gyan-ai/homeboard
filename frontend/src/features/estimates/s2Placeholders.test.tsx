import { screen, within } from "@testing-library/react";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { makeEstimate } from "./header/testData";

const ID = "0198f0a0-0000-7000-8000-000000000042";

beforeEach(() => {
  stubApi({});
});

const PAGES: [path: string, heading: string, subnav: string, tabs: string[]][] = [
  [
    "/catalog/cost-codes",
    "Cost codes",
    "Catalog sections",
    ["Cost codes", "Items", "Starter sets"],
  ],
  ["/catalog/items", "Items", "Catalog sections", ["Cost codes", "Items", "Starter sets"]],
  [
    "/catalog/starter-sets",
    "Starter sets",
    "Catalog sections",
    ["Cost codes", "Items", "Starter sets"],
  ],
  ["/estimates", "Estimates", "Estimates sections", ["Estimates", "Templates"]],
  ["/estimates/templates", "Templates", "Estimates sections", ["Estimates", "Templates"]],
  [`/estimates/templates/${ID}`, "Template", "Estimates sections", ["Estimates", "Templates"]],
];

describe("Sprint 2 placeholder screens (S2-001 AC2)", () => {
  it.each(PAGES)(
    "%s shows its heading, sub-navigation and Coming soon",
    async (path, heading, subnav, tabs) => {
      renderRoute(path, signedInAs("owner"));
      expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
      expect(screen.getByText("Coming soon in this sprint")).toBeInTheDocument();
      const nav = screen.getByRole("navigation", { name: subnav });
      expect(
        within(nav)
          .getAllByRole("link")
          .map((link) => link.textContent),
      ).toEqual(tabs);
      expect(within(nav).getAllByRole("link")[0]).toHaveClass("min-h-11");
      expect(within(nav).getByRole("list")).toHaveClass("overflow-x-auto");
    },
  );

  it("the estimate editor frame has a back link, heading, body and totals area", async () => {
    stubApi({
      [`GET /api/v1/estimates/${ID}`]: () =>
        jsonResponse(makeEstimate({ id: ID, name: "Estimate" })),
    });
    renderRoute(`/estimates/${ID}`, signedInAs("project_manager"));
    expect(await screen.findByRole("heading", { level: 1, name: "Estimate" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to estimates" })).toHaveAttribute(
      "href",
      "/estimates",
    );
    expect(screen.getByTestId("estimate-body")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Estimate totals" })).toBeInTheDocument();
    expect(screen.getByText("Coming soon in this sprint")).toBeInTheDocument();
  });

  it("/catalog redirects to /catalog/cost-codes", async () => {
    const { router } = renderRoute("/catalog", signedInAs("office"));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Cost codes" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/catalog/cost-codes");
  });

  it.each([
    "/catalog/items",
    "/catalog/cost-codes",
    "/estimates",
    "/estimates/templates",
    `/estimates/${ID}`,
  ])("Field opening %s directly gets the not-allowed screen", async (path) => {
    renderRoute(path, signedInAs("field"));
    expect(
      await screen.findByRole("heading", { name: "You don't have access to this page" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Coming soon in this sprint")).not.toBeInTheDocument();
  });
});
