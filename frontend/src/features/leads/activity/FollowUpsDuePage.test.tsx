import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { sam } from "../testData";
import type { FollowUp } from "./queries";
import { FOLLOW_UPS, makeFollowUp } from "./testData";

const overdue = makeFollowUp({
  id: "f1",
  lead_id: "0198f0a0-0000-7000-8000-00000000d011",
  lead_title: "Old porch",
  due_on: "2026-12-09",
  bucket: "overdue",
});
const today = makeFollowUp({
  id: "f2",
  lead_id: "0198f0a0-0000-7000-8000-00000000d012",
  lead_title: "Garage",
  due_on: "2026-12-12",
  bucket: "today",
  note: null,
});
const upcoming = makeFollowUp({
  id: "f3",
  lead_id: "0198f0a0-0000-7000-8000-00000000d013",
  lead_title: "Deck",
  due_on: "2026-12-18",
  bucket: "upcoming",
});

function stubDue(byScope: Record<string, FollowUp[]>) {
  return stubApi({
    [FOLLOW_UPS]: (request) =>
      jsonResponse(byScope[new URL(request.url).searchParams.get("scope") ?? ""] ?? []),
  });
}

describe("Follow-ups due (S1-005 AC5, AC12)", () => {
  it("groups Overdue, Today and Upcoming in date order, each linking to the lead", async () => {
    stubDue({ mine: [overdue, today, upcoming] });
    renderRoute("/leads/follow-ups", signedInAs("project_manager"));
    expect(await screen.findByRole("heading", { level: 1, name: "Follow-ups due" })).toBeVisible();
    const headings = await screen.findAllByRole("heading", { level: 2 });
    expect(headings.map((h) => h.textContent)).toEqual([
      "Overdue (1)",
      "Today (1)",
      "Upcoming (next 7 days) (1)",
    ]);
    const overdueSection = screen.getByRole("region", { name: "Overdue (1)" });
    const link = within(overdueSection).getByRole("link", { name: "Old porch" });
    expect(link).toHaveAttribute("href", `/leads/${overdue.lead_id}`);
    expect(within(overdueSection).getByText("Follow up on Dec 9, 2026")).toBeInTheDocument();
    expect(within(overdueSection).getByText("Overdue")).toBeInTheDocument();
    // "Mine" does not repeat the assignee.
    expect(screen.queryByText(/Assigned to/)).not.toBeInTheDocument();
  });

  it("toggles between Mine and Everyone", async () => {
    const api = stubDue({ mine: [], all: [upcoming] });
    renderRoute("/leads/follow-ups", signedInAs("owner"));
    expect(await screen.findByText("Nothing due")).toBeInTheDocument();
    const mine = screen.getByRole("button", { name: "Mine" });
    const everyone = screen.getByRole("button", { name: "Everyone" });
    expect(mine).toHaveAttribute("aria-pressed", "true");
    expect(everyone).toHaveClass("min-h-11");
    await userEvent.click(everyone);
    expect(everyone).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByRole("link", { name: "Deck" })).toBeInTheDocument();
    expect(screen.getByText(`Assigned to ${sam.display_name}`)).toBeInTheDocument();
    await waitFor(() => {
      expect(
        api.calls
          .filter((c) => c.key === FOLLOW_UPS)
          .map((c) => new URL(c.request.url).searchParams.get("scope")),
      ).toEqual(["mine", "all"]);
    });
  });

  it("says Nothing due when the list is empty", async () => {
    stubDue({ mine: [] });
    renderRoute("/leads/follow-ups", signedInAs("project_manager"));
    expect(await screen.findByText("Nothing due")).toBeInTheDocument();
    expect(
      screen.getByText("No follow-ups assigned to you are due in the next 7 days."),
    ).toBeInTheDocument();
  });
});
