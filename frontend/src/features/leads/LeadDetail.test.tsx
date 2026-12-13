import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi, type Handler } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import {
  LEADS,
  LEAD_ID,
  TEAM,
  leadPage,
  leadPath,
  makeLead,
  makeLeadContact,
  team,
} from "./testData";
import type { Lead } from "./queries";

const GET_LEAD = `GET ${leadPath()}`;
const STATUS = `POST ${leadPath()}/status`;
const ACK = `POST ${leadPath()}/acknowledge`;
const ARCHIVE = `DELETE ${leadPath()}`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function bodyOf(request: Request) {
  return (await request.clone().json()) as Record<string, unknown>;
}

async function openDetail(
  lead: Lead = makeLead(),
  routes: Record<string, Handler> = {},
  options: ReturnType<typeof signedInAs> = signedInAs("owner"),
) {
  let current = lead;
  const api = stubApi({
    [GET_LEAD]: () => jsonResponse(current),
    [LEADS]: () => jsonResponse(leadPage([])),
    [TEAM]: () => jsonResponse(team),
    // S1-005 slots: an empty timeline and no follow-up.
    [`GET ${leadPath()}/timeline`]: () => jsonResponse([]),
    [`GET ${leadPath()}/follow-up`]: () =>
      jsonResponse({ follow_up: null, org_today: "2026-12-12" }),
    // S2-005: the lead's Estimates section.
    [`GET ${leadPath()}/estimates`]: () => jsonResponse([]),
    [STATUS]: async (request) => {
      const body = (await request.clone().json()) as {
        status: Lead["status"];
        lost_reason: string | null;
      };
      current = {
        ...current,
        status: body.status,
        lost_reason: body.status === "lost" ? body.lost_reason : null,
        is_unseen: false,
      };
      return jsonResponse(current);
    },
    ...routes,
  });
  const result = renderRoute(`/leads/${LEAD_ID}`, options);
  await screen.findByRole("heading", { level: 1, name: lead.title });
  return { ...result, api };
}

describe("Lead detail (S1-003 AC5 to AC7)", () => {
  it("shows the fields, contacts, money as 2 decimals and who updated it", async () => {
    const lead = makeLead({
      estimated_value: "1000.00",
      contacts: [
        makeLeadContact(),
        makeLeadContact({
          contact_id: "0198f0a0-0000-7000-8000-00000000c002",
          display_name: "Old Partner",
          email: null,
          phone: null,
          is_primary: false,
          archived: true,
        }),
      ],
    });
    const { api } = await openDetail(lead);
    expect(screen.getByText("$1,000.00")).toBeInTheDocument();
    expect(screen.getByText("60%")).toBeInTheDocument();
    expect(screen.getByText("Mar 15, 2027")).toBeInTheDocument();
    expect(screen.getByText("Referral")).toBeInTheDocument();
    expect(screen.getByText("Kitchen")).toBeInTheDocument();
    expect(screen.getByText("12 Oak St")).toBeInTheDocument();
    expect(screen.getByText("Wants an island.")).toBeInTheDocument();
    const contacts = screen.getByRole("heading", { name: "Contacts" }).parentElement as HTMLElement;
    expect(within(contacts).getByRole("link", { name: "Dana Homeowner" })).toBeInTheDocument();
    expect(within(contacts).getByText("Primary")).toBeInTheDocument();
    expect(within(contacts).getByText("Archived")).toBeInTheDocument();
    expect(within(contacts).getByRole("link", { name: "(555) 010-2000" })).toHaveAttribute(
      "href",
      "tel:5550102000",
    );
    // Timestamps in the org's zone (America/New_York): 16:30Z is 11:30 AM.
    expect(screen.getByText("Updated by Sam Seller, Dec 2, 2026, 11:30 AM")).toBeInTheDocument();
    expect(screen.getByText("Created by Ada Builder, Dec 1, 2026, 10:00 AM")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Edit" })).toHaveAttribute(
      "href",
      `/leads/${LEAD_ID}/edit`,
    );
    // A seen lead is not acknowledged again.
    expect(api.count(ACK)).toBe(0);
  });

  it("changes the status to any other status", async () => {
    const success = vi.spyOn(toast, "success");
    const { api } = await openDetail();
    const status = screen.getByRole("combobox", { name: "Status" });
    expect(status).toHaveValue("new");
    await userEvent.selectOptions(status, "won");
    await waitFor(() => {
      expect(status).toHaveValue("won");
    });
    const call = api.calls.find((c) => c.key === STATUS);
    expect(await bodyOf((call as { request: Request }).request)).toEqual({
      status: "won",
      lost_reason: null,
    });
    expect(success).toHaveBeenCalledWith("Moved to Won.");
    await userEvent.selectOptions(status, "contacted");
    await waitFor(() => {
      expect(status).toHaveValue("contacted");
    });
    expect(api.count(STATUS)).toBe(2);
  });

  it("moving to Lost asks for an optional reason and saves it", async () => {
    const { api } = await openDetail();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Status" }), "lost");
    const dialog = await screen.findByRole("dialog", { name: "Mark this lead as lost?" });
    expect(api.count(STATUS)).toBe(0);
    await userEvent.type(
      within(dialog).getByLabelText("Lost reason (optional)"),
      "Went with a cheaper bid",
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as lost" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    const call = api.calls.find((c) => c.key === STATUS);
    expect(await bodyOf((call as { request: Request }).request)).toEqual({
      status: "lost",
      lost_reason: "Went with a cheaper bid",
    });
    expect(await screen.findByText("Went with a cheaper bid")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Status" })).toHaveValue("lost");
  });

  it("Lost without a reason sends null; Cancel sends nothing", async () => {
    const { api } = await openDetail();
    const status = screen.getByRole("combobox", { name: "Status" });
    await userEvent.selectOptions(status, "lost");
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(api.count(STATUS)).toBe(0);
    expect(status).toHaveValue("new");

    await userEvent.selectOptions(status, "lost");
    await userEvent.click(await screen.findByRole("button", { name: "Mark as lost" }));
    await waitFor(() => {
      expect(api.count(STATUS)).toBe(1);
    });
    const call = api.calls.find((c) => c.key === STATUS);
    expect(await bodyOf((call as { request: Request }).request)).toEqual({
      status: "lost",
      lost_reason: null,
    });
  });

  it("a reason over 500 characters is caught before sending", async () => {
    const { api } = await openDetail();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Status" }), "lost");
    const dialog = await screen.findByRole("dialog");
    const box = within(dialog).getByLabelText("Lost reason (optional)");
    await userEvent.click(box);
    await userEvent.paste("x".repeat(501));
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as lost" }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent(
      "The reason can be at most 500 characters.",
    );
    expect(api.count(STATUS)).toBe(0);
  });

  it("a failed status change shows an error, keeps the saved status and no success toast", async () => {
    const success = vi.spyOn(toast, "success");
    await openDetail(makeLead(), { [STATUS]: () => new Response(null, { status: 500 }) });
    const status = screen.getByRole("combobox", { name: "Status" });
    await userEvent.selectOptions(status, "estimating");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn't change the status. Please try again.",
    );
    expect(status).toHaveValue("new");
    expect(success).not.toHaveBeenCalled();
  });

  it("acknowledges an unseen lead once when opened", async () => {
    const { api } = await openDetail(
      makeLead({ is_unseen: true, origin: "public_form", created_by: null, updated_by: null }),
      { [ACK]: noContent },
    );
    await waitFor(() => {
      expect(api.count(ACK)).toBe(1);
    });
    expect(screen.getByText(/^Created by the website form,/)).toBeInTheDocument();
    // Still one call after the refetch the acknowledgement triggers.
    await waitFor(() => {
      expect(api.count(GET_LEAD)).toBeGreaterThanOrEqual(2);
    });
    expect(api.count(ACK)).toBe(1);
  });

  it("archives after confirmation and returns to the list", async () => {
    const success = vi.spyOn(toast, "success");
    const { api, router } = await openDetail(makeLead(), { [ARCHIVE]: noContent });
    await userEvent.click(screen.getByRole("button", { name: "Archive" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Archive Dana kitchen?" });
    expect(api.count(ARCHIVE)).toBe(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Archive lead" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/leads");
    });
    expect(api.count(ARCHIVE)).toBe(1);
    expect(success).toHaveBeenCalledWith("Lead archived.");
  });

  it("a failed archive stays on the lead with an error", async () => {
    const success = vi.spyOn(toast, "success");
    const { router } = await openDetail(makeLead(), {
      [ARCHIVE]: () => new Response(null, { status: 503 }),
    });
    await userEvent.click(screen.getByRole("button", { name: "Archive" }));
    const dialog = await screen.findByRole("alertdialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Archive lead" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "We couldn't archive this lead. Please try again.",
    );
    expect(router.state.location.pathname).toBe(`/leads/${LEAD_ID}`);
    expect(success).not.toHaveBeenCalled();
  });

  it("an archived or foreign lead shows Lead not found", async () => {
    stubApi({ [GET_LEAD]: () => errorResponse(404, "not_found", "Not found") });
    renderRoute(`/leads/${LEAD_ID}`, signedInAs("owner"));
    expect(await screen.findByText("Lead not found")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to leads" })).toHaveAttribute("href", "/leads");
  });

  it("a load failure offers a retry", async () => {
    let fail = true;
    stubApi({
      [GET_LEAD]: () => (fail ? new Response(null, { status: 500 }) : jsonResponse(makeLead())),
    });
    renderRoute(`/leads/${LEAD_ID}`, signedInAs("owner"));
    expect(await screen.findByText("We couldn't load this lead.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Dana kitchen" }),
    ).toBeInTheDocument();
  });

  it("renders with the stub slots and no console errors (S1-005 slots)", async () => {
    await openDetail();
    // setup.ts fails the test on any console.error/warn; the slots render nothing yet.
    expect(screen.getByRole("heading", { name: "Contacts" })).toBeInTheDocument();
  });
});

describe("Estimates section (S2-001 AC4)", () => {
  it.each(["owner", "project_manager"] as const)("is shown to %s", async (role) => {
    await openDetail(
      makeLead(),
      { [`GET ${leadPath()}/estimates`]: () => jsonResponse([]) },
      signedInAs(role),
    );
    expect(screen.getByRole("heading", { level: 2, name: "Estimates" })).toBeInTheDocument();
    expect(await screen.findByText("No estimates yet")).toBeInTheDocument();
  });

  it("is absent when the role holds neither estimates.manage nor financials.view", async () => {
    const base = signedInAs("owner");
    await openDetail(
      makeLead(),
      {},
      {
        ...base,
        currentOrgs: base.currentOrgs.map((org) => ({
          ...org,
          permissions: ["app.access", "leads.manage", "contacts.manage"],
        })),
      },
    );
    expect(screen.queryByRole("heading", { name: "Estimates" })).not.toBeInTheDocument();
  });
});

describe("Not spam (S1-007)", () => {
  const NOT_SPAM = `POST ${leadPath()}/not-spam`;

  it("is offered only on a possible-spam lead, and moves it into the pipeline", async () => {
    const success = vi.spyOn(toast, "success");
    let current = makeLead({ possible_spam: true, contacts: [] });
    const { api } = await openDetail(current, {
      [GET_LEAD]: () => jsonResponse(current),
      [NOT_SPAM]: () => {
        current = { ...current, possible_spam: false, contacts: [makeLeadContact()] };
        return jsonResponse(current);
      },
    });
    expect(screen.getByText("Possible spam")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: `Not spam: ${current.title}` }));
    await waitFor(() => {
      expect(api.count(NOT_SPAM)).toBe(1);
    });
    await waitFor(() => {
      expect(screen.queryByText("Possible spam")).toBeNull();
    });
    expect(screen.queryByRole("button", { name: /^Not spam/ })).toBeNull();
    expect(success).toHaveBeenCalledWith("Moved to your pipeline as a new lead.");
  });

  it("shows nothing on a normal lead", async () => {
    await openDetail();
    expect(screen.queryByRole("button", { name: /^Not spam/ })).toBeNull();
  });

  it("explains a 422 when the lead was already handled", async () => {
    await openDetail(makeLead({ possible_spam: true }), {
      [NOT_SPAM]: () =>
        errorResponse(422, "business_rule_violation", "This lead isn't marked as possible spam.", {
          details: [{ field: "lead_id", message: "x", code: "not_possible_spam" }],
        }),
    });
    await userEvent.click(screen.getByRole("button", { name: /^Not spam/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already moved to your pipeline");
  });
});
