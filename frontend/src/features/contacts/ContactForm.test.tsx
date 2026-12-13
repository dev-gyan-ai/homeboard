import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ContactForm } from "./ContactForm";
import { makeContact, page } from "./testData";

const LIST = "GET /api/v1/contacts";
const CREATE = "POST /api/v1/contacts";

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function openForm() {
  renderRoute("/contacts/new", signedInAs("office"));
  await screen.findByRole("heading", { level: 1, name: "New contact" });
}

async function bodyOf(request: Request) {
  return (await request.clone().json()) as Record<string, unknown>;
}

describe("New contact form (S1-002 AC1, AC2)", () => {
  it("shows Trade only for subcontractors and vendors", async () => {
    stubApi({});
    await openForm();
    expect(screen.queryByLabelText("Trade")).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Subcontractor"));
    expect(screen.getByLabelText("Trade")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Vendor"));
    expect(screen.getByLabelText("Trade")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Client"));
    expect(screen.queryByLabelText("Trade")).not.toBeInTheDocument();
  });

  it("does not validate or send the hidden Trade after switching to Client (review A6)", async () => {
    const created = makeContact({ name: "Dana" });
    const api = stubApi({
      [CREATE]: () => jsonResponse(created, 201),
      [LIST]: () => jsonResponse(page([created])),
    });
    await openForm();
    await userEvent.click(screen.getByLabelText("Subcontractor"));
    await userEvent.type(screen.getByLabelText("Name"), "Dana");
    await userEvent.click(screen.getByLabelText("Trade"));
    await userEvent.paste("a".repeat(81));
    await userEvent.click(screen.getByLabelText("Client"));
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Contacts" })).toBeInTheDocument();
    const post = api.calls.find((c) => c.key === CREATE);
    expect(await bodyOf((post as { request: Request }).request)).toMatchObject({
      type: "client",
      trade: null,
    });
  });

  it("creates a contact and returns to the list", async () => {
    const created = makeContact({ type: "sub", display_name: "Pat Plumber", name: "Pat Plumber" });
    const api = stubApi({
      [CREATE]: () => jsonResponse(created, 201),
      [LIST]: () => jsonResponse(page([created])),
    });
    await openForm();
    await userEvent.click(screen.getByLabelText("Subcontractor"));
    await userEvent.type(screen.getByLabelText("Name"), "Pat Plumber");
    await userEvent.type(screen.getByLabelText("Trade"), "Plumbing");
    await userEvent.type(screen.getByLabelText("Email"), "pat@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Contacts" })).toBeInTheDocument();
    const post = api.calls.find((c) => c.key === CREATE);
    expect(await bodyOf((post as { request: Request }).request)).toMatchObject({
      type: "sub",
      name: "Pat Plumber",
      company: null,
      trade: "Plumbing",
      email: "pat@example.com",
      confirm_duplicate: false,
    });
  });

  it("shows inline errors and sends nothing when name and company are blank", async () => {
    const api = stubApi({});
    await openForm();
    await userEvent.type(screen.getByLabelText("Email"), "not-an-email");
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    expect(await screen.findByText("Enter a name or a company.")).toBeInTheDocument();
    expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveAttribute("aria-invalid", "true");
    expect(api.count(CREATE)).toBe(0);
  });

  it("shows a length error for an overlong name", async () => {
    const api = stubApi({});
    await openForm();
    await userEvent.click(screen.getByLabelText("Name"));
    await userEvent.paste("a".repeat(121));
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    expect(await screen.findByText("Name can be at most 120 characters.")).toBeInTheDocument();
    expect(api.count(CREATE)).toBe(0);
  });

  it("maps invalid_characters to plain wording on the matching field", async () => {
    stubApi({
      [CREATE]: () =>
        errorResponse(422, "validation_error", "raw validator text", {
          details: [
            { field: "body.notes", message: "raw validator text", code: "invalid_characters" },
          ],
        }),
    });
    await openForm();
    await userEvent.type(screen.getByLabelText("Name"), "Dana");
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    expect(await screen.findByText("Remove unsupported characters.")).toBeInTheDocument();
    expect(screen.getByLabelText("Notes")).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText(/raw validator/)).not.toBeInTheDocument();
  });

  it("maps a server field error to plain wording", async () => {
    stubApi({
      [CREATE]: () =>
        errorResponse(422, "validation_error", "value is not a valid email address: bad", {
          details: [
            { field: "body.email", message: "value is not a valid email address: bad", code: "x" },
          ],
        }),
    });
    await openForm();
    await userEvent.type(screen.getByLabelText("Name"), "Dana");
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.queryByText(/value is not a valid/)).not.toBeInTheDocument();
  });

  it("shows a friendly message when saving fails, never a success", async () => {
    stubApi({ [CREATE]: () => errorResponse(500, "internal_error", "boom") });
    await openForm();
    await userEvent.type(screen.getByLabelText("Name"), "Dana");
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    expect(
      await screen.findByText("We couldn't save this contact. Please try again."),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "New contact" })).toBeInTheDocument();
  });
});

describe("Duplicate warning (S1-002 AC5)", () => {
  const existing = makeContact({ id: "0198f0a0-0000-7000-8000-00000000c009" });
  const conflict = () =>
    jsonResponse(
      {
        error: {
          code: "possible_duplicate",
          message: "A contact with this email already exists.",
          details: null,
          request_id: "r1",
        },
        duplicates: [
          {
            id: existing.id,
            type: "client",
            name: existing.name,
            company: null,
            display_name: existing.display_name,
            email: existing.email,
            phone: existing.phone,
            archived: false,
          },
        ],
      },
      409,
    );

  async function submitDuplicate() {
    await userEvent.type(screen.getByLabelText("Name"), "Dana H");
    await userEvent.type(screen.getByLabelText("Email"), "dana@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Save contact" }));
    return screen.findByRole("dialog");
  }

  it("names the existing contact, offers Open, and saves anyway", async () => {
    let confirmed = false;
    const api = stubApi({
      [CREATE]: async (request) => {
        const body = await bodyOf(request);
        confirmed = body["confirm_duplicate"] === true;
        return confirmed ? jsonResponse(makeContact({ name: "Dana H" }), 201) : conflict();
      },
      [LIST]: () => jsonResponse(page([existing])),
    });
    await openForm();
    const dialog = await submitDuplicate();
    expect(within(dialog).getByText("Dana Homeowner")).toBeInTheDocument();
    expect(within(dialog).getByRole("link", { name: "Open Dana Homeowner" })).toHaveAttribute(
      "href",
      `/contacts/${existing.id}`,
    );
    await userEvent.click(within(dialog).getByRole("button", { name: "Save anyway" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Contacts" })).toBeInTheDocument();
    expect(api.count(CREATE)).toBe(2);
    expect(confirmed).toBe(true);
  });

  it("going back keeps the form and sends no second request", async () => {
    const api = stubApi({ [CREATE]: conflict });
    await openForm();
    const dialog = await submitDuplicate();
    await userEvent.click(within(dialog).getByRole("button", { name: "Go back" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(screen.getByLabelText("Email")).toHaveValue("dana@example.com");
    expect(api.count(CREATE)).toBe(1);
  });
});

describe("ContactForm clientOnly (S1-015 review A4)", () => {
  it("submits type client even when the contact being edited is not a client", async () => {
    const onSubmit = vi.fn((values: { type: string }) =>
      Promise.resolve(makeContact({ type: values.type as "client" })),
    );
    render(
      <ContactForm
        clientOnly
        contact={makeContact({ type: "sub", name: "Pat Plumber" })}
        onSubmit={onSubmit}
        onSaved={() => undefined}
        onCancel={() => undefined}
        submitLabel="Save"
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalled();
    });
    expect(onSubmit.mock.calls[0]?.[0]).toMatchObject({ type: "client" });
  });
});
