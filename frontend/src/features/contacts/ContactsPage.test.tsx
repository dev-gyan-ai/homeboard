import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { makeContact, page } from "./testData";

const LIST = "GET /api/v1/contacts";

const dana = makeContact();
const acme = makeContact({
  id: "0198f0a0-0000-7000-8000-00000000c002",
  type: "sub",
  name: null,
  company: "Acme Plumbing",
  display_name: "Acme Plumbing",
  email: "office@acme.example",
  phone: "555-0100",
  trade: "Plumbing",
});

function queryOf(call: { request: Request }) {
  return new URL(call.request.url).searchParams;
}

describe("Contacts list (S1-002 AC3, AC9, AC10)", () => {
  it("lists contacts with tap-to-call and tap-to-email links of at least 44 px", async () => {
    stubApi({ [LIST]: () => jsonResponse(page([dana, acme])) });
    renderRoute("/contacts", signedInAs("office"));
    expect(await screen.findByRole("heading", { level: 1, name: "Contacts" })).toBeInTheDocument();
    const cards = await screen.findByRole("list", { name: "Contacts" });
    expect(cards).toHaveClass("md:hidden");
    const card = within(cards).getAllByRole("listitem")[0] as HTMLElement;
    expect(within(card).getByRole("link", { name: "Dana Homeowner" })).toHaveAttribute(
      "href",
      expect.stringContaining("/contacts/"),
    );
    const phone = within(card).getByRole("link", { name: "(555) 010-2000" });
    expect(phone).toHaveAttribute("href", "tel:5550102000");
    expect(phone).toHaveClass("min-h-11");
    const email = within(card).getByRole("link", { name: "dana@example.com" });
    expect(email).toHaveAttribute("href", "mailto:dana@example.com");
    expect(email).toHaveClass("min-h-11");
    // The table shows the same rows from the md breakpoint up.
    expect(
      screen.getByRole("table", { name: "Contacts table" }).closest(".md\\:block"),
    ).toHaveClass("hidden");
    expect(within(cards).getByText("Subcontractor")).toBeInTheDocument();
  });

  it("shows the empty state with an add button when there are no contacts", async () => {
    stubApi({ [LIST]: () => jsonResponse(page([])) });
    renderRoute("/contacts", signedInAs("owner"));
    expect(await screen.findByText("No contacts yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add your first contact" })).toHaveAttribute(
      "href",
      "/contacts/new",
    );
  });

  it("searches after a short pause and shows 'No contacts match'", async () => {
    const api = stubApi({
      [LIST]: (request) =>
        new URL(request.url).searchParams.get("q") === "zzz"
          ? jsonResponse(page([]))
          : jsonResponse(page([dana])),
    });
    const { router } = renderRoute("/contacts", signedInAs("owner"));
    await screen.findAllByRole("link", { name: "Dana Homeowner" });
    await userEvent.type(screen.getByRole("searchbox", { name: "Search contacts" }), "zzz");
    expect(await screen.findByText("No contacts match")).toBeInTheDocument();
    expect(router.state.location.search).toMatchObject({ q: "zzz" });
    const searches = api.calls.filter((c) => c.key === LIST).map((c) => queryOf(c).get("q"));
    expect(searches).toContain("zzz");
    // typing "zzz" quickly is one request, not three
    expect(searches.filter((q) => q !== null)).toEqual(["zzz"]);
    expect(screen.queryByText("No contacts yet")).not.toBeInTheDocument();
  });

  it("filters by type and reads q and type from the URL", async () => {
    const api = stubApi({ [LIST]: () => jsonResponse(page([acme])) });
    renderRoute("/contacts?q=acme&type=sub", signedInAs("owner"));
    await screen.findAllByRole("link", { name: "Acme Plumbing" });
    expect(screen.getByRole("searchbox", { name: "Search contacts" })).toHaveValue("acme");
    expect(screen.getByRole("combobox", { name: "Type" })).toHaveValue("sub");
    const first = api.calls.find((c) => c.key === LIST);
    expect(first && queryOf(first).get("type")).toBe("sub");
    expect(first && queryOf(first).get("q")).toBe("acme");

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Type" }), "vendor");
    await waitFor(() => {
      expect(api.calls.some((c) => c.key === LIST && queryOf(c).get("type") === "vendor")).toBe(
        true,
      );
    });
  });

  it("clears the search box when the URL loses q, and limits it to 100 characters (review A5, A7)", async () => {
    stubApi({ [LIST]: () => jsonResponse(page([dana])) });
    const { router } = renderRoute("/contacts?q=ann", signedInAs("owner"));
    const box = await screen.findByRole("searchbox", { name: "Search contacts" });
    expect(box).toHaveValue("ann");
    expect(box).toHaveAttribute("maxlength", "100");
    await act(async () => {
      await router.navigate({ to: "/contacts" });
    });
    await waitFor(() => {
      expect(box).toHaveValue("");
    });
    // stays cleared after the debounce would have fired
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 400));
    });
    expect(box).toHaveValue("");
    expect(router.state.location.search).not.toHaveProperty("q", "ann");
  });

  it("shows plain wording when the search has unsupported characters", async () => {
    stubApi({
      [LIST]: () =>
        errorResponse(422, "validation_error", "raw validator text", {
          details: [{ field: "q", message: "raw validator text", code: "invalid_characters" }],
        }),
    });
    renderRoute("/contacts?q=bad", signedInAs("owner"));
    expect(await screen.findByText("Remove unsupported characters.")).toBeInTheDocument();
    expect(screen.queryByText(/raw validator/)).not.toBeInTheDocument();
  });

  it("ignores invalid values in the URL", async () => {
    const api = stubApi({ [LIST]: () => jsonResponse(page([dana])) });
    renderRoute("/contacts?type=banana", signedInAs("owner"));
    await screen.findAllByRole("link", { name: "Dana Homeowner" });
    const first = api.calls.find((c) => c.key === LIST);
    expect(first && queryOf(first).get("type")).toBeNull();
  });

  it("loads the next page", async () => {
    const api = stubApi({
      [LIST]: (request) =>
        new URL(request.url).searchParams.get("cursor") === "c2"
          ? jsonResponse(page([acme]))
          : jsonResponse(page([dana], "c2")),
    });
    renderRoute("/contacts", signedInAs("owner"));
    await screen.findAllByRole("link", { name: "Dana Homeowner" });
    await userEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findAllByRole("link", { name: "Acme Plumbing" })).not.toHaveLength(0);
    expect(screen.getAllByRole("link", { name: "Dana Homeowner" })).not.toHaveLength(0);
    expect(api.count(LIST)).toBe(2);
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("shows an error with a retry button", async () => {
    let fail = true;
    stubApi({
      [LIST]: () =>
        fail ? errorResponse(500, "internal_error", "boom") : jsonResponse(page([dana])),
    });
    renderRoute("/contacts", signedInAs("owner"));
    expect(await screen.findByText("We couldn't load your contacts.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findAllByRole("link", { name: "Dana Homeowner" })).not.toHaveLength(0);
  });
});

describe("Contacts permissions (S1-002 AC6)", () => {
  it.each(["/contacts", "/contacts/new", "/contacts/0198f0a0-0000-7000-8000-00000000c001"])(
    "Field opening %s sees the not-allowed screen and no request is made",
    async (path) => {
      const api = stubApi({});
      renderRoute(path, signedInAs("field"));
      expect(
        await screen.findByRole("heading", { name: "You don't have access to this page" }),
      ).toBeInTheDocument();
      expect(api.calls.filter((c) => c.key.includes("/api/v1/contacts"))).toEqual([]);
    },
  );

  it("hides Contacts from the Field navigation", async () => {
    stubApi({});
    renderRoute("/", signedInAs("field"));
    await screen.findAllByRole("navigation");
    expect(screen.queryByRole("link", { name: "Contacts" })).not.toBeInTheDocument();
  });
});
