import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import {
  TEMPLATE,
  TEMPLATES,
  TEMPLATE_2_ID,
  TEMPLATE_ID,
  makeTemplate,
  makeTemplateSheet,
  templatePage,
} from "./testData";

const LIST = `GET ${TEMPLATES}`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

const two = [
  makeTemplate(),
  makeTemplate({
    id: TEMPLATE_2_ID,
    name: "Bath refresh",
    description: null,
    line_count: 1,
    grand_total: "1234.5",
  }),
];

describe("template list (S2-010 AC2, AC10)", () => {
  it("shows name, description, line count and the server total as cards with 44 px links", async () => {
    stubApi({ [LIST]: () => jsonResponse(templatePage(two)) });
    renderRoute("/estimates/templates", signedInAs("owner"));
    const list = await screen.findByRole("list", { name: "Templates" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    const first = within(rows[0] as HTMLElement);
    expect(first.getByRole("link", { name: "Kitchen remodel" })).toHaveAttribute(
      "href",
      `/estimates/templates/${TEMPLATE_ID}`,
    );
    expect(first.getByRole("link", { name: "Kitchen remodel" })).toHaveClass("min-h-11");
    expect(first.getByText("Mid-range kitchen")).toBeInTheDocument();
    expect(first.getByText("2 lines")).toBeInTheDocument();
    expect(first.getByText("$167.48")).toBeInTheDocument();
    const second = within(rows[1] as HTMLElement);
    expect(second.getByText("1 line")).toBeInTheDocument();
    expect(second.getByText("$1,234.50")).toBeInTheDocument();
    expect(first.getByRole("button", { name: /Edit details of/ })).toHaveClass("min-h-11");
  });

  it("searches by name through the q parameter", async () => {
    const api = stubApi({ [LIST]: () => jsonResponse(templatePage(two)) });
    renderRoute("/estimates/templates", signedInAs("owner"));
    await screen.findByRole("list", { name: "Templates" });
    await userEvent.type(screen.getByLabelText("Search templates"), "bath");
    await waitFor(() => {
      expect(api.calls.some((c) => new URL(c.request.url).searchParams.get("q") === "bath")).toBe(
        true,
      );
    });
  });

  it("Office sees the list and no edit or archive actions", async () => {
    stubApi({ [LIST]: () => jsonResponse(templatePage(two)) });
    renderRoute("/estimates/templates", signedInAs("office"));
    expect(await screen.findByRole("link", { name: "Kitchen remodel" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Edit details/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive/ })).not.toBeInTheDocument();
  });

  it("renames and re-describes with the template's lock_version as base_version", async () => {
    let body: Record<string, unknown> = {};
    stubApi({
      [LIST]: () => jsonResponse(templatePage(two)),
      [`GET ${TEMPLATE}/sheet`]: () => jsonResponse(makeTemplateSheet()),
      [`PATCH ${TEMPLATE}`]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(makeTemplateSheet({}, { name: "Kitchen deluxe" }));
      },
    });
    renderRoute("/estimates/templates", signedInAs("project_manager"));
    await userEvent.click(
      await screen.findByRole("button", { name: "Edit details of Kitchen remodel" }),
    );
    const name = await screen.findByLabelText("Template name");
    await userEvent.clear(name);
    await userEvent.type(name, "Kitchen deluxe");
    const description = screen.getByLabelText("Description");
    await userEvent.clear(description);
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(body).toEqual({ name: "Kitchen deluxe", description: null, base_version: 5 });
    });
  });

  it("a taken name is shown on the name field (422 template_name_taken)", async () => {
    stubApi({
      [LIST]: () => jsonResponse(templatePage(two)),
      [`GET ${TEMPLATE}/sheet`]: () => jsonResponse(makeTemplateSheet()),
      [`PATCH ${TEMPLATE}`]: () =>
        errorResponse(422, "template_name_taken", "internal text", {
          details: [{ field: "body.name", message: "internal text", code: "template_name_taken" }],
        }),
    });
    renderRoute("/estimates/templates", signedInAs("owner"));
    await userEvent.click(
      await screen.findByRole("button", { name: "Edit details of Kitchen remodel" }),
    );
    const name = await screen.findByLabelText("Template name");
    await userEvent.type(name, " 2");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(
      await screen.findByText("A template with this name already exists."),
    ).toBeInTheDocument();
    expect(screen.queryByText("internal text")).not.toBeInTheDocument();
  });

  it("archives after a confirmation and refreshes the list", async () => {
    let archived = false;
    const api = stubApi({
      [LIST]: () => jsonResponse(templatePage(archived ? [two[1] as never] : two)),
      [`DELETE ${TEMPLATE}`]: () => {
        archived = true;
        return noContent();
      },
    });
    renderRoute("/estimates/templates", signedInAs("owner"));
    await userEvent.click(await screen.findByRole("button", { name: "Archive Kitchen remodel" }));
    expect(api.count(`DELETE ${TEMPLATE}`)).toBe(0);
    await userEvent.click(await screen.findByRole("button", { name: "Archive template" }));
    await waitFor(() => {
      expect(screen.queryByRole("link", { name: "Kitchen remodel" })).not.toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: "Bath refresh" })).toBeInTheDocument();
  });
});

describe("template list states (S2-010 AC11)", () => {
  it("an organization with no templates shows the empty text", async () => {
    stubApi({ [LIST]: () => jsonResponse(templatePage([])) });
    renderRoute("/estimates/templates", signedInAs("owner"));
    expect(
      await screen.findByText("No templates yet. Save an estimate as a template to reuse it"),
    ).toBeInTheDocument();
  });

  it("a failed load shows an error and Try again reloads", async () => {
    let fail = true;
    stubApi({
      [LIST]: () =>
        fail ? errorResponse(500, "server_error", "boom") : jsonResponse(templatePage(two)),
    });
    renderRoute("/estimates/templates", signedInAs("owner"));
    expect(await screen.findByText("We couldn't load the templates.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: "Kitchen remodel" })).toBeInTheDocument();
  });
});

describe("list edits use the serialised queue (A7)", () => {
  it("sends the lock_version of the cached sheet, not the list row's", async () => {
    let body: Record<string, unknown> = {};
    stubApi({
      [LIST]: () => jsonResponse(templatePage(two)),
      [`GET ${TEMPLATE}/sheet`]: () => jsonResponse(makeTemplateSheet({}, { lock_version: 9 })),
      [`PATCH ${TEMPLATE}`]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(makeTemplateSheet({}, { name: "Renamed", lock_version: 10 }));
      },
    });
    renderRoute("/estimates/templates", signedInAs("owner"));
    await userEvent.click(
      await screen.findByRole("button", { name: "Edit details of Kitchen remodel" }),
    );
    const name = await screen.findByLabelText("Template name");
    await userEvent.clear(name);
    await userEvent.type(name, "Renamed");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(body["base_version"]).toBe(9);
    });
  });
});
