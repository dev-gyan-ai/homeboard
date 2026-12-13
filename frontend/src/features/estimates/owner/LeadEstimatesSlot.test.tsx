import { screen } from "@testing-library/react";
import { stubApi } from "@/test/api";
import { currentOrg, membership, meWith, orgA, signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import {
  LEAD_ID,
  leadPath,
  makeLead,
  LEADS,
  TEAM,
  leadPage,
  team,
} from "@/features/leads/testData";
import { makeSummary } from "../header/testData";

function stubLead() {
  return stubApi({
    [`GET ${leadPath()}`]: () => jsonResponse(makeLead()),
    [LEADS]: () => jsonResponse(leadPage([])),
    [TEAM]: () => jsonResponse(team),
    [`GET ${leadPath()}/timeline`]: () => jsonResponse([]),
    [`GET ${leadPath()}/follow-up`]: () =>
      jsonResponse({ follow_up: null, org_today: "2026-12-12" }),
    [`GET ${leadPath()}/estimates`]: () => jsonResponse([makeSummary({ name: "Kitchen" })]),
  });
}

describe("lead Estimates section (S2-005 AC1, AC5)", () => {
  it("lists the lead's estimates with a Create estimate action for an owner", async () => {
    stubLead();
    renderRoute(`/leads/${LEAD_ID}`, signedInAs("owner"));
    expect(await screen.findByRole("heading", { level: 2, name: "Estimates" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /Kitchen/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create estimate" })).toBeInTheDocument();
  });

  it("is not rendered without estimates or financials permission (no section, no request)", async () => {
    const api = stubLead();
    renderRoute(`/leads/${LEAD_ID}`, {
      me: meWith([membership(orgA, "owner")], orgA.id),
      currentOrgs: [currentOrg(orgA, "owner", ["app.access", "leads.manage"])],
    });
    await screen.findByRole("heading", { level: 1, name: "Dana kitchen" });
    expect(screen.queryByRole("heading", { name: "Estimates" })).not.toBeInTheDocument();
    expect(api.count(`GET ${leadPath()}/estimates`)).toBe(0);
  });
});
