import { screen, waitFor, within } from "@testing-library/react";
import { toast } from "sonner";
import { vi } from "vitest";
import userEvent from "@testing-library/user-event";
import { makeContact, page } from "@/features/contacts/testData";
import { errorResponse, stubApi, type Handler } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import {
  CREATE_LEAD,
  LEADS,
  LEAD_ID,
  TEAM,
  leadPage,
  leadPath,
  makeLead,
  makeLeadContact,
  me,
  sam,
  team,
} from "./testData";

const CONTACTS = "GET /api/v1/contacts";
const GET_LEAD = `GET ${leadPath()}`;
const PATCH_LEAD = `PATCH ${leadPath()}`;

const existing = makeContact({
  id: "0198f0a0-0000-7000-8000-00000000c009",
  name: "Erin Existing",
  display_name: "Erin Existing",
  email: "erin@example.com",
});

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function bodyOf(request: Request) {
  return (await request.clone().json()) as Record<string, unknown>;
}

function stubCreate(create: Handler) {
  return stubApi({
    [CREATE_LEAD]: create,
    [CONTACTS]: () => jsonResponse(page([existing])),
    [TEAM]: () => jsonResponse(team),
    [GET_LEAD]: () => jsonResponse(makeLead()),
    [LEADS]: () => jsonResponse(leadPage([])),
  });
}

async function openCreate() {
  const result = renderRoute("/leads/new", signedInAs("project_manager"));
  await screen.findByRole("heading", { level: 1, name: "New lead" });
  return result;
}

/** Types a name into the contact picker and chooses "Create '<name>'". */
async function addNewContact(label: string, name: string) {
  await userEvent.type(screen.getByRole("combobox", { name: label }), name);
  await userEvent.click(await screen.findByRole("option", { name: `Create '${name}'` }));
}

async function pickExisting(label: string, text: string, name: string) {
  await userEvent.type(screen.getByRole("combobox", { name: label }), text);
  await userEvent.click(await screen.findByRole("option", { name: new RegExp(name) }));
}

describe("New lead (S1-003 AC1 to AC3)", () => {
  it("creates a lead with an inline contact; money stays a string; status is not sent", async () => {
    const api = stubCreate(() => jsonResponse(makeLead({ title: "Pat New" }), 201));
    const { router } = await openCreate();
    // The salesperson starts as the current user.
    await waitFor(() => {
      expect(screen.getByRole("combobox", { name: "Salesperson" })).toHaveValue(me.id);
    });
    await addNewContact("Contact 1", "Pat New");
    await userEvent.type(screen.getByLabelText("Contact 1 email (optional)"), "pat@example.com");
    await userEvent.type(screen.getByLabelText("Address"), "1 Elm St");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Source" }), "yard_sign");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Project type" }), "bath");
    await userEvent.type(screen.getByLabelText("Estimated value ($)"), "25000.50");
    await userEvent.type(screen.getByLabelText("Confidence (%)"), "75");
    await userEvent.type(screen.getByLabelText("Projected sale date"), "2027-04-01");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Salesperson" }), sam.id);
    await userEvent.type(screen.getByLabelText("Notes"), "Two baths.");
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));

    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/leads/${LEAD_ID}`);
    });
    expect(await screen.findByText("Pat New saved.")).toBeInTheDocument();
    const post = api.calls.find((c) => c.key === CREATE_LEAD);
    expect(await bodyOf((post as { request: Request }).request)).toEqual({
      title: null,
      contacts: [
        {
          new_contact: { name: "Pat New", email: "pat@example.com", phone: null },
          is_primary: true,
        },
      ],
      address: "1 Elm St",
      source: "yard_sign",
      project_type: "bath",
      estimated_value: "25000.50",
      confidence: 75,
      projected_sale_date: "2027-04-01",
      salesperson_user_id: sam.id,
      notes: "Two baths.",
    });
  });

  it("links an existing contact and a new one, with the chosen one as primary", async () => {
    const api = stubCreate(() => jsonResponse(makeLead(), 201));
    await openCreate();
    await pickExisting("Contact 1", "eri", "Erin Existing");
    await userEvent.click(screen.getByRole("button", { name: "Add another contact" }));
    await addNewContact("Contact 2", "Sky Spouse");
    const radios = screen.getAllByRole("radio", { name: "Primary contact" });
    expect(radios[0]).toBeChecked();
    await userEvent.click(radios[1] as HTMLElement);
    await userEvent.type(screen.getByLabelText("Title"), "Erin and Sky remodel");
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
    await waitFor(() => {
      expect(api.count(CREATE_LEAD)).toBe(1);
    });
    const body = await bodyOf(
      (api.calls.find((c) => c.key === CREATE_LEAD) as { request: Request }).request,
    );
    expect(body["title"]).toBe("Erin and Sky remodel");
    expect(body["contacts"]).toEqual([
      { contact_id: existing.id, is_primary: false },
      { new_contact: { name: "Sky Spouse", email: null, phone: null }, is_primary: true },
    ]);
  });

  it("removing the primary contact makes the first remaining one primary", async () => {
    const api = stubCreate(() => jsonResponse(makeLead(), 201));
    await openCreate();
    await addNewContact("Contact 1", "First");
    await userEvent.click(screen.getByRole("button", { name: "Add another contact" }));
    await addNewContact("Contact 2", "Second");
    await userEvent.click(
      screen.getAllByRole("radio", { name: "Primary contact" })[1] as HTMLElement,
    );
    await userEvent.click(screen.getByRole("button", { name: "Remove contact 2" }));
    expect(screen.getAllByRole("radio", { name: "Primary contact" })).toHaveLength(1);
    expect(screen.getByRole("radio", { name: "Primary contact" })).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
    await waitFor(() => {
      expect(api.count(CREATE_LEAD)).toBe(1);
    });
    const body = await bodyOf(
      (api.calls.find((c) => c.key === CREATE_LEAD) as { request: Request }).request,
    );
    expect(body["contacts"]).toEqual([
      { new_contact: { name: "First", email: null, phone: null }, is_primary: true },
    ]);
  });

  it("validates before sending: a contact is required, money and confidence rules", async () => {
    const api = stubCreate(() => jsonResponse(makeLead(), 201));
    await openCreate();
    await userEvent.type(screen.getByLabelText("Estimated value ($)"), "1.005");
    await userEvent.type(screen.getByLabelText("Confidence (%)"), "50.5");
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
    expect(await screen.findByText("Choose a contact or create a new one.")).toBeInTheDocument();
    expect(screen.getByText("Use at most 2 decimal places")).toBeInTheDocument();
    expect(screen.getByText("Enter a whole number from 0 to 100.")).toBeInTheDocument();
    expect(screen.getByLabelText("Estimated value ($)")).toHaveAttribute("aria-invalid", "true");

    await userEvent.clear(screen.getByLabelText("Estimated value ($)"));
    await userEvent.type(screen.getByLabelText("Estimated value ($)"), "-1");
    await userEvent.clear(screen.getByLabelText("Confidence (%)"));
    await userEvent.type(screen.getByLabelText("Confidence (%)"), "101");
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
    expect(await screen.findByText("Amount can't be negative")).toBeInTheDocument();
    expect(screen.getByText("Enter a whole number from 0 to 100.")).toBeInTheDocument();

    await userEvent.clear(screen.getByLabelText("Estimated value ($)"));
    await userEvent.type(screen.getByLabelText("Estimated value ($)"), "1234567890123");
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
    expect(await screen.findByText("Enter an amount like 1250.00")).toBeInTheDocument();
    expect(api.count(CREATE_LEAD)).toBe(0);
  });

  it("checks a new contact's email and phone", async () => {
    const api = stubCreate(() => jsonResponse(makeLead(), 201));
    await openCreate();
    await addNewContact("Contact 1", "Pat New");
    await userEvent.type(screen.getByLabelText("Contact 1 email (optional)"), "not-an-email");
    await userEvent.type(screen.getByLabelText("Contact 1 phone (optional)"), "call me");
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(
      screen.getByText("Use only digits and + ( ) - . # x in the phone number."),
    ).toBeInTheDocument();
    expect(api.count(CREATE_LEAD)).toBe(0);
  });

  it("maps server field errors to plain wording, never the raw validator text", async () => {
    stubCreate(() =>
      errorResponse(422, "validation_error", "Request validation failed.", {
        details: [
          { field: "body.estimated_value", message: "raw money text", code: "money_too_precise" },
          {
            field: "body.salesperson_user_id",
            message: "raw sp text",
            code: "invalid_salesperson",
          },
          { field: "body.source", message: "Input should be 'website_form', ...", code: "enum" },
          { field: "body.contacts.0.new_contact.email", message: "raw email", code: "value_error" },
          { field: "body.contacts", message: "raw contacts", code: "primary_contact" },
        ],
      }),
    );
    const { router } = await openCreate();
    await addNewContact("Contact 1", "Pat New");
    await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
    expect(await screen.findByText("Use at most 2 decimal places")).toBeInTheDocument();
    expect(screen.getByText("Choose a salesperson from your team.")).toBeInTheDocument();
    expect(screen.getByText("Choose a source from the list.")).toBeInTheDocument();
    expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Mark exactly one contact as primary.")).toBeInTheDocument();
    for (const raw of ["raw money text", "raw sp text", "raw email", "raw contacts"]) {
      expect(screen.queryByText(raw)).not.toBeInTheDocument();
    }
    expect(screen.getByLabelText("Estimated value ($)")).toHaveFocus();
    expect(router.state.location.pathname).toBe("/leads/new");
  });

  it.each([
    [new Response(null, { status: 500 }), "We couldn't save this lead. Please try again."],
    [
      errorResponse(422, "contact_archived", "Contact archived."),
      "One of these contacts was archived. Remove it or choose another contact.",
    ],
    [
      errorResponse(404, "not_found", "Contact not found."),
      "One of these contacts is no longer available. Remove it and choose it again.",
    ],
  ])(
    "a failed save shows a form error and never a success toast (%#)",
    async (response, message) => {
      const success = vi.spyOn(toast, "success");
      stubCreate(() => response);
      const { router } = await openCreate();
      await addNewContact("Contact 1", "Pat New");
      await userEvent.click(screen.getByRole("button", { name: "Save lead" }));
      expect(await screen.findByRole("alert")).toHaveTextContent(message);
      expect(success).not.toHaveBeenCalled();
      expect(router.state.location.pathname).toBe("/leads/new");
    },
  );

  it("is one column with 44 px controls", async () => {
    stubCreate(() => jsonResponse(makeLead(), 201));
    await openCreate();
    const form = screen.getByRole("button", { name: "Save lead" }).closest("form") as HTMLElement;
    expect(form).toHaveClass("flex-col");
    for (const name of ["Source", "Project type", "Salesperson"]) {
      expect(screen.getByRole("combobox", { name })).toHaveClass("h-11");
    }
    for (const label of ["Title", "Address", "Estimated value ($)", "Confidence (%)"]) {
      expect(screen.getByLabelText(label)).toHaveClass("h-11");
    }
    expect(screen.getByLabelText("Estimated value ($)")).toHaveAttribute("inputmode", "decimal");
    expect(screen.getByRole("radio", { name: "Primary contact" }).closest("label")).toHaveClass(
      "min-h-11",
    );
  });
});

describe("Edit lead (S1-003 AC6)", () => {
  async function openEdit(lead = makeLead(), patch: Handler = () => jsonResponse(lead)) {
    const api = stubApi({
      [GET_LEAD]: () => jsonResponse(lead),
      [PATCH_LEAD]: patch,
      [CONTACTS]: () => jsonResponse(page([existing])),
      [TEAM]: () => jsonResponse(team),
      [LEADS]: () => jsonResponse(leadPage([])),
    });
    const result = renderRoute(`/leads/${LEAD_ID}/edit`, signedInAs("owner"));
    await screen.findByRole("heading", { level: 1, name: `Edit ${lead.title}` });
    return { ...result, api };
  }

  it("starts from the lead and sends only the changed fields", async () => {
    const { api, router } = await openEdit();
    expect(screen.getByLabelText("Title")).toHaveValue("Dana kitchen");
    expect(screen.getByLabelText("Estimated value ($)")).toHaveValue("25000.50");
    expect(screen.getByLabelText("Confidence (%)")).toHaveValue("60");
    expect(screen.getByRole("combobox", { name: "Source" })).toHaveValue("referral");
    await userEvent.clear(screen.getByLabelText("Estimated value ($)"));
    await userEvent.type(screen.getByLabelText("Estimated value ($)"), "1000");
    await userEvent.clear(screen.getByLabelText("Confidence (%)"));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/leads/${LEAD_ID}`);
    });
    expect(await screen.findByText("Lead saved.")).toBeInTheDocument();
    const patch = api.calls.find((c) => c.key === PATCH_LEAD);
    expect(await bodyOf((patch as { request: Request }).request)).toEqual({
      estimated_value: "1000",
      confidence: null,
    });
  });

  it("changing contacts sends the whole set", async () => {
    const lead = makeLead({
      contacts: [
        makeLeadContact(),
        makeLeadContact({
          contact_id: "0198f0a0-0000-7000-8000-00000000c002",
          display_name: "Old Partner",
          is_primary: false,
          archived: true,
        }),
      ],
    });
    const { api } = await openEdit(lead);
    expect(screen.getByText("Archived contact")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Remove contact 2" }));
    await userEvent.click(screen.getByRole("button", { name: "Add another contact" }));
    await pickExisting("Contact 2", "eri", "Erin Existing");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(api.count(PATCH_LEAD)).toBe(1);
    });
    const body = await bodyOf(
      (api.calls.find((c) => c.key === PATCH_LEAD) as { request: Request }).request,
    );
    expect(body).toEqual({
      contacts: [
        { contact_id: "0198f0a0-0000-7000-8000-00000000c001", is_primary: true },
        { contact_id: existing.id, is_primary: false },
      ],
    });
  });

  it("saving without changes sends nothing", async () => {
    const { api, router } = await openEdit();
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/leads/${LEAD_ID}`);
    });
    expect(await screen.findByText("No changes to save.")).toBeInTheDocument();
    expect(api.count(PATCH_LEAD)).toBe(0);
  });

  it("a failed save keeps the form open with a plain error", async () => {
    const success = vi.spyOn(toast, "success");
    const { router } = await openEdit(makeLead(), () =>
      errorResponse(404, "not_found", "The requested resource was not found."),
    );
    await userEvent.type(screen.getByLabelText("Address"), " Apt 2");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This lead or one of its contacts is no longer available.");
    expect(success).not.toHaveBeenCalled();
    expect(router.state.location.pathname).toBe(`/leads/${LEAD_ID}/edit`);
  });

  it("an archived or foreign lead shows Lead not found", async () => {
    stubApi({ [GET_LEAD]: () => errorResponse(404, "not_found", "Not found") });
    renderRoute(`/leads/${LEAD_ID}/edit`, signedInAs("owner"));
    expect(await screen.findByText("Lead not found")).toBeInTheDocument();
    const back = screen.getByRole("link", { name: "Back to leads" });
    expect(within(back.parentElement as HTMLElement).queryByRole("form")).toBeNull();
  });
});
