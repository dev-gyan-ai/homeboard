import { makeSheet } from "./sheet/testData";
import { screen } from "@testing-library/react";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { makeEstimate } from "./header/testData";

const ID = "0198f0a0-0000-7000-8000-000000000042";

beforeEach(() => {
  stubApi({});
});
describe("Sprint 2 placeholder screens (S2-001 AC2)", () => {
  it("the estimate editor has a back link, heading, sheet body and totals area (S2-006)", async () => {
    stubApi({
      [`GET /api/v1/estimates/${ID}`]: () =>
        jsonResponse(makeEstimate({ id: ID, name: "Estimate" })),
      [`GET /api/v1/estimates/${ID}/sheet`]: () =>
        jsonResponse(makeSheet({}, { id: ID, name: "Estimate" })),
    });
    renderRoute(`/estimates/${ID}`, signedInAs("project_manager"));
    expect(await screen.findByRole("heading", { level: 1, name: "Estimate" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to estimates" })).toHaveAttribute(
      "href",
      "/estimates",
    );
    expect(await screen.findByTestId("estimate-body")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Estimate totals" })).toBeInTheDocument();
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
