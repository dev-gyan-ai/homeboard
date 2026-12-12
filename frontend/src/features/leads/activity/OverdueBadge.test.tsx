import { screen, waitFor, within } from "@testing-library/react";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { LEADS, LEAD_ID, TEAM, leadPage, makeLeadItem, team } from "../testData";
import { FOLLOW_UPS, makeFollowUp } from "./testData";

const otherId = "0198f0a0-0000-7000-8000-00000000d002";

describe("Overdue badge on lead cards (S1-005 AC6)", () => {
  it("shows Overdue only on leads whose open follow-up is overdue, with one shared request", async () => {
    const api = stubApi({
      [LEADS]: () =>
        jsonResponse(
          leadPage([makeLeadItem(), makeLeadItem({ id: otherId, title: "Lee addition" })]),
        ),
      [TEAM]: () => jsonResponse(team),
      [FOLLOW_UPS]: () =>
        jsonResponse([
          makeFollowUp({ lead_id: LEAD_ID, bucket: "overdue", due_on: "2026-12-10" }),
          makeFollowUp({ id: "f2", lead_id: otherId, bucket: "today", due_on: "2026-12-12" }),
        ]),
    });
    renderRoute("/leads?view=list", signedInAs("owner"));
    // Cards (phones) and table rows (desktop) both carry the slot.
    const rows = (name: string) =>
      screen.getAllByRole("link", { name }).map((link) => link.closest("li, tr") as HTMLElement);
    await screen.findAllByRole("link", { name: "Dana kitchen" });
    await waitFor(() => {
      for (const row of rows("Dana kitchen")) {
        expect(within(row).getByText("Overdue")).toBeInTheDocument();
      }
    });
    for (const row of rows("Lee addition")) {
      expect(within(row).queryByText("Overdue")).not.toBeInTheDocument();
    }
    expect(api.count(FOLLOW_UPS)).toBe(1);
    const call = api.calls.find((c) => c.key === FOLLOW_UPS) as { request: Request };
    expect(new URL(call.request.url).searchParams.get("scope")).toBe("all");
  });

  it("renders nothing when the follow-ups request fails", async () => {
    stubApi({
      [LEADS]: () => jsonResponse(leadPage([makeLeadItem()])),
      [TEAM]: () => jsonResponse(team),
    });
    renderRoute("/leads?view=list", signedInAs("owner"));
    await screen.findAllByRole("link", { name: "Dana kitchen" });
    expect(screen.queryByText("Overdue")).not.toBeInTheDocument();
  });
});
