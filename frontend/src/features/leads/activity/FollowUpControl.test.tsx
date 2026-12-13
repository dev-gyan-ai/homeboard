import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi, type Handler } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { LEADS, LEAD_ID, TEAM, leadPage, leadPath, makeLead, sam, team } from "../testData";
import type { Lead } from "../queries";
import type { FollowUp } from "./queries";
import {
  FOLLOW_UP_ID,
  GET_FOLLOW_UP,
  ORG_TODAY,
  SET_FOLLOW_UP,
  TIMELINE,
  createdEntry,
  followUpPath,
  followUpState,
  makeFollowUp,
} from "./testData";

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function openLead(
  followUp: FollowUp | null,
  routes: Record<string, Handler> = {},
  lead: Lead = makeLead(),
) {
  let current = followUp;
  const api = stubApi({
    [`GET ${leadPath()}`]: () => jsonResponse(lead),
    [LEADS]: () => jsonResponse(leadPage([])),
    [TEAM]: () => jsonResponse(team),
    [TIMELINE]: () => jsonResponse([createdEntry]),
    [GET_FOLLOW_UP]: () => jsonResponse(followUpState(current)),
    ...routes,
  });
  const result = renderRoute(`/leads/${LEAD_ID}`, signedInAs("owner"));
  const control = await screen.findByTestId("follow-up-control");
  return {
    ...result,
    api,
    control,
    setFollowUp: (next: FollowUp | null) => {
      current = next;
    },
  };
}

async function bodyOf(api: ReturnType<typeof stubApi>, key: string) {
  const call = api.calls.find((c) => c.key === key);
  return (await (call as { request: Request }).request.clone().json()) as Record<string, unknown>;
}

describe("Follow-up control (S1-005 AC4, AC7)", () => {
  it("shows 'No follow-up' and sets one: min is the org's today, salesperson by default", async () => {
    const success = vi.spyOn(toast, "success");
    const saved = makeFollowUp({ assignee: { id: team[0]?.user_id ?? "", display_name: "Ada" } });
    const { api, control, setFollowUp } = await openLead(null, {
      [SET_FOLLOW_UP]: () => {
        setFollowUp(saved);
        return jsonResponse(saved);
      },
    });
    expect(within(control).getByText("No follow-up")).toBeInTheDocument();
    await userEvent.click(within(control).getByRole("button", { name: "Set follow-up" }));
    const dialog = await screen.findByRole("dialog", { name: "Set follow-up" });
    const date = within(dialog).getByLabelText("Follow up on");
    expect(date).toHaveAttribute("min", ORG_TODAY);
    expect(date).toHaveValue(ORG_TODAY);
    // The lead's salesperson (Ada, makeLead's default) is preselected.
    await waitFor(() => {
      expect(within(dialog).getByRole("combobox", { name: "Assigned to" })).toHaveValue(
        team[0]?.user_id,
      );
    });
    fireEvent.change(date, { target: { value: "2026-12-15" } });
    await userEvent.type(within(dialog).getByLabelText("Note (optional)"), " Send revised quote ");
    await userEvent.selectOptions(
      within(dialog).getByRole("combobox", { name: "Assigned to" }),
      sam.id,
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "Save follow-up" }));
    await waitFor(() => {
      expect(api.count(SET_FOLLOW_UP)).toBe(1);
    });
    expect(await bodyOf(api, SET_FOLLOW_UP)).toEqual({
      due_on: "2026-12-15",
      note: "Send revised quote",
      assignee_user_id: sam.id,
    });
    await waitFor(() => {
      expect(success).toHaveBeenCalledWith("Follow-up set for Dec 15, 2026.");
    });
    expect(await within(control).findByText("Follow up on Dec 15, 2026")).toBeInTheDocument();
    expect(within(control).getByText(/Send revised quote/)).toBeInTheDocument();
  });

  it("rejects a past date before sending and maps the server's due_in_past", async () => {
    const { api, control } = await openLead(null, {
      [SET_FOLLOW_UP]: () =>
        errorResponse(422, "validation_error", "Request validation failed.", {
          details: [{ field: "body.due_on", message: "x", code: "due_in_past" }],
        }),
    });
    await userEvent.click(within(control).getByRole("button", { name: "Set follow-up" }));
    const dialog = await screen.findByRole("dialog", { name: "Set follow-up" });
    const date = within(dialog).getByLabelText("Follow up on");
    fireEvent.change(date, { target: { value: "2026-12-11" } });
    await userEvent.click(within(dialog).getByRole("button", { name: "Save follow-up" }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Pick today or a later date.");
    expect(api.count(SET_FOLLOW_UP)).toBe(0);
    // The server's day may have moved on since the page loaded: its answer is shown plainly.
    fireEvent.change(date, { target: { value: ORG_TODAY } });
    await userEvent.click(within(dialog).getByRole("button", { name: "Save follow-up" }));
    await waitFor(() => {
      expect(api.count(SET_FOLLOW_UP)).toBe(1);
    });
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Pick today or a later date.",
    );
  });

  it("marks done and clears", async () => {
    const complete = `POST ${followUpPath(FOLLOW_UP_ID)}/complete`;
    const clear = `DELETE ${followUpPath(FOLLOW_UP_ID)}`;
    const { api, control, setFollowUp } = await openLead(
      makeFollowUp({ bucket: "overdue", due_on: "2026-12-10" }),
      {
        [complete]: () => {
          setFollowUp(null);
          return noContent();
        },
        [clear]: () =>
          errorResponse(422, "validation_error", "x", {
            details: [{ field: "", message: "x", code: "follow_up_closed" }],
          }),
      },
    );
    expect(within(control).getByText("Follow up on Dec 10, 2026")).toBeInTheDocument();
    expect(within(control).getByText("Overdue")).toBeInTheDocument();
    expect(within(control).getByText(/Assigned to Sam Seller/)).toBeInTheDocument();
    await userEvent.click(within(control).getByRole("button", { name: "Clear" }));
    expect(await within(control).findByRole("alert")).toHaveTextContent(
      "This follow-up was already closed.",
    );
    await userEvent.click(within(control).getByRole("button", { name: "Mark done" }));
    await waitFor(() => {
      expect(api.count(complete)).toBe(1);
    });
    expect(await within(control).findByText("No follow-up")).toBeInTheDocument();
  });

  it("Won and Lost leads can't get a new follow-up, but an old one can be closed", async () => {
    const { control } = await openLead(makeFollowUp(), {}, makeLead({ status: "won" }));
    expect(within(control).getByRole("button", { name: "Change follow-up" })).toBeDisabled();
    expect(
      within(control).getByText("Won and Lost leads can't get a new follow-up."),
    ).toBeInTheDocument();
    expect(within(control).getByRole("button", { name: "Mark done" })).toBeEnabled();
    expect(within(control).getByRole("button", { name: "Clear" })).toBeEnabled();
  });
});
