import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { makeContact, page } from "./testData";

const contact = makeContact();
const PATH = `/contacts/${contact.id}`;
const ONE = `/api/v1/contacts/${contact.id}`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

describe("Contact detail, edit and archive (S1-002 AC4)", () => {
  it("shows the contact with tap-to-call and tap-to-email", async () => {
    stubApi({ [`GET ${ONE}`]: () => jsonResponse(contact) });
    renderRoute(PATH, signedInAs("office"));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Dana Homeowner" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "(555) 010-2000" })).toHaveAttribute(
      "href",
      "tel:5550102000",
    );
    expect(screen.getByRole("link", { name: "dana@example.com" })).toHaveAttribute(
      "href",
      "mailto:dana@example.com",
    );
  });

  it("edits and saves with PATCH", async () => {
    let current = contact;
    const api = stubApi({
      [`GET ${ONE}`]: () => jsonResponse(current),
      [`PATCH ${ONE}`]: async (request) => {
        const body = (await request.json()) as { notes: string };
        current = { ...current, notes: body.notes, updated_at: "2026-12-02T10:00:00Z" };
        return jsonResponse(current);
      },
      "GET /api/v1/contacts": () => jsonResponse(page([current])),
    });
    renderRoute(PATH, signedInAs("owner"));
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Name")).toHaveValue("Dana Homeowner");
    await userEvent.type(screen.getByLabelText("Notes"), "Prefers texts");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Prefers texts")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(api.count(`PATCH ${ONE}`)).toBe(1);
  });

  it("archives after confirming and returns to the list", async () => {
    const api = stubApi({
      [`GET ${ONE}`]: () => jsonResponse(contact),
      [`DELETE ${ONE}`]: () => noContent(),
      "GET /api/v1/contacts": () => jsonResponse(page([])),
    });
    renderRoute(PATH, signedInAs("project_manager"));
    await userEvent.click(await screen.findByRole("button", { name: "Archive" }));
    expect(await screen.findByRole("alertdialog")).toBeInTheDocument();
    expect(api.count(`DELETE ${ONE}`)).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: "Archive contact" }));
    expect(await screen.findByText("No contacts yet")).toBeInTheDocument();
    expect(api.count(`DELETE ${ONE}`)).toBe(1);
  });

  it("keeps the dialog open with an error when archiving fails", async () => {
    stubApi({
      [`GET ${ONE}`]: () => jsonResponse(contact),
      [`DELETE ${ONE}`]: () => errorResponse(500, "internal_error", "boom"),
    });
    renderRoute(PATH, signedInAs("owner"));
    await userEvent.click(await screen.findByRole("button", { name: "Archive" }));
    await userEvent.click(await screen.findByRole("button", { name: "Archive contact" }));
    expect(
      await screen.findByText("We couldn't archive this contact. Please try again."),
    ).toBeInTheDocument();
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  it("shows an archived contact read-only", async () => {
    stubApi({ [`GET ${ONE}`]: () => jsonResponse({ ...contact, archived: true }) });
    renderRoute(PATH, signedInAs("owner"));
    expect(await screen.findByText("Archived")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
  });

  it("shows 'Contact not found' on a 404", async () => {
    stubApi({ [`GET ${ONE}`]: () => errorResponse(404, "not_found", "Not found") });
    renderRoute(PATH, signedInAs("owner"));
    expect(await screen.findByText("Contact not found")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole("link", { name: "Back to contacts" })).toBeInTheDocument();
    });
  });
});
