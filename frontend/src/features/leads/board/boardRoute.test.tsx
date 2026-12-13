import { screen, waitFor } from "@testing-library/react";
import { signedInAs, orgA } from "@/test/orgs";
import { renderRoute, testMe } from "@/test/render";
import { sam } from "../testData";
import { getLeadsPrefs, setLeadsPrefs } from "../viewPreference";
import { card, desktop, stubBoard } from "./testData";

describe("Board route (S1-004 AC6, AC8)", () => {
  beforeEach(desktop);

  it("AC6: choosing the board is remembered, so /leads opens it", async () => {
    stubBoard({ new: [card(1, "new")] });
    const first = renderRoute("/leads/board", signedInAs("owner"));
    await screen.findByText("Lead 1");
    await waitFor(() => {
      expect(getLeadsPrefs(testMe.user.id, orgA.id)).toEqual({ view: "board" });
    });
    first.unmount();

    const { router } = renderRoute("/leads", signedInAs("owner"));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/leads/board");
    });
    await screen.findByText("Lead 1");
  });

  it("AC6: stored filters are applied, sent to every column, and written back on change", async () => {
    setLeadsPrefs(testMe.user.id, orgA.id, {
      view: "board",
      salespersonId: sam.id,
      source: "referral",
    });
    const api = stubBoard({ new: [card(1, "new")] });
    const { router } = renderRoute("/leads/board", signedInAs("owner"));
    await screen.findByText("Lead 1");
    expect(router.state.location.search).toMatchObject({
      salespersonId: sam.id,
      source: "referral",
    });
    const params = api.listParams();
    expect(params).toHaveLength(6);
    for (const p of params) {
      expect(p.get("salesperson_id")).toBe(sam.id);
      expect(p.get("source")).toBe("referral");
    }
  });

  it("AC6: filters in the URL win over stored ones and are remembered", async () => {
    setLeadsPrefs(testMe.user.id, orgA.id, { view: "board", source: "referral" });
    const api = stubBoard({ new: [card(1, "new")] });
    renderRoute("/leads/board?projectType=kitchen", signedInAs("owner"));
    await screen.findByText("Lead 1");
    for (const p of api.listParams()) {
      expect(p.get("project_type")).toBe("kitchen");
      expect(p.get("source")).toBeNull();
    }
    await waitFor(() => {
      expect(getLeadsPrefs(testMe.user.id, orgA.id)).toEqual({
        view: "board",
        projectType: "kitchen",
      });
    });
  });

  it("AC8: Office and Field users see the not-allowed screen and no lead request is made", async () => {
    for (const role of ["office", "field"] as const) {
      const api = stubBoard({ new: [card(1, "new")] });
      const { unmount } = renderRoute("/leads/board", signedInAs(role));
      expect(
        await screen.findByRole("heading", { name: "You don't have access to this page" }),
      ).toBeInTheDocument();
      expect(api.listParams()).toHaveLength(0);
      unmount();
    }
  });
});
