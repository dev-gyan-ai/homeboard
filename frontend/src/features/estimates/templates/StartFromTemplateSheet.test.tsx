import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { makeProject, projectId } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, makeEstimate, makeSummary } from "../header/testData";
import { makeSheet } from "../sheet/testData";
import { TEMPLATES, TEMPLATE_2_ID, TEMPLATE_ID, makeTemplate, templatePage } from "./testData";

const PROJECT = `/api/v1/projects/${projectId}`;
const START = `POST ${TEMPLATES}/${TEMPLATE_ID}/start`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

const templates = [
  makeTemplate(),
  makeTemplate({
    id: TEMPLATE_2_ID,
    name: "Bath refresh",
    description: null,
    line_count: 0,
    grand_total: "0.00",
  }),
];

function open(
  role: "owner" | "office" | "project_manager",
  extra: Record<string, (request: Request) => Response | Promise<Response>> = {},
  existing = [makeSummary()],
) {
  const api = stubApi({
    [`GET ${PROJECT}`]: () => jsonResponse(makeProject()),
    [`GET ${PROJECT}/overview`]: () => jsonResponse({}),
    [`GET ${PROJECT}/estimates`]: () => jsonResponse(existing),
    [`GET ${TEMPLATES}`]: () => jsonResponse(templatePage(templates)),
    [`GET /api/v1/estimates/${ESTIMATE_ID}`]: () =>
      jsonResponse(makeEstimate({ name: "Kitchen remodel" })),
    [`GET /api/v1/estimates/${ESTIMATE_ID}/sheet`]: () =>
      jsonResponse(makeSheet({}, { name: "Kitchen remodel" })),
    ...extra,
  });
  renderRoute(`/projects/${projectId}/estimate`, signedInAs(role));
  return api;
}

describe("Start from template (S2-010 AC3, AC10)", () => {
  it("takes three taps: open, pick, create; the name is prefilled and the editor opens", async () => {
    let body: Record<string, unknown> = {};
    const api = open("project_manager", {
      [START]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(makeEstimate({ name: "Kitchen remodel" }), 201);
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Start from template" })); // tap 1
    const list = await screen.findByRole("list", { name: "Templates" });
    const card = within(list).getByRole("button", { name: /Kitchen remodel/ });
    expect(card).toHaveClass("min-h-11");
    expect(within(card).getByText("2 lines ·", { exact: false })).toBeInTheDocument();
    expect(within(card).getByText("$167.48")).toBeInTheDocument();
    await userEvent.click(card); // tap 2
    expect(screen.getByLabelText("Estimate name")).toHaveValue("Kitchen remodel");
    await userEvent.click(screen.getByRole("button", { name: "Create estimate" })); // tap 3
    await waitFor(() => {
      expect(api.count(START)).toBe(1);
    });
    expect(body).toEqual({ lead_id: null, project_id: projectId, name: "Kitchen remodel" });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Kitchen remodel" }),
    ).toBeInTheDocument();
  });

  it("the name can be changed before creating", async () => {
    let body: Record<string, unknown> = {};
    open("owner", {
      [START]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(makeEstimate(), 201);
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Start from template" }));
    await userEvent.click(await screen.findByRole("button", { name: /Kitchen remodel/ }));
    const name = screen.getByLabelText("Estimate name");
    await userEvent.clear(name);
    await userEvent.type(name, "Smith kitchen");
    await userEvent.click(screen.getByRole("button", { name: "Create estimate" }));
    await waitFor(() => {
      expect(body["name"]).toBe("Smith kitchen");
    });
  });

  it("is a full-screen panel below md with a search box", async () => {
    const api = open("owner");
    await userEvent.click(await screen.findByRole("button", { name: "Start from template" }));
    const panel = await screen.findByRole("dialog", { name: "Start from template" });
    expect(panel).toHaveClass("max-md:w-full");
    expect(panel).toHaveClass("max-md:max-w-none");
    await userEvent.type(screen.getByLabelText("Search templates"), "bath");
    await waitFor(() => {
      expect(api.calls.some((c) => new URL(c.request.url).searchParams.get("q") === "bath")).toBe(
        true,
      );
    });
  });

  it("a name that is blank is refused on the field", async () => {
    const api = open("owner");
    await userEvent.click(await screen.findByRole("button", { name: "Start from template" }));
    await userEvent.click(await screen.findByRole("button", { name: /Kitchen remodel/ }));
    await userEvent.clear(screen.getByLabelText("Estimate name"));
    await userEvent.click(screen.getByRole("button", { name: "Create estimate" }));
    expect(await screen.findByText("Enter a name for this template")).toBeInTheDocument();
    expect(api.count(START)).toBe(0);
  });

  it("a failed start shows plain wording and nothing is created", async () => {
    open("owner", {
      [START]: () => errorResponse(404, "not_found", "internal text"),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Start from template" }));
    await userEvent.click(await screen.findByRole("button", { name: /Kitchen remodel/ }));
    await userEvent.click(screen.getByRole("button", { name: "Create estimate" }));
    expect(
      await screen.findByText("This template, estimate, lead or project is no longer available."),
    ).toBeInTheDocument();
    expect(screen.queryByText("internal text")).not.toBeInTheDocument();
  });

  it("Office does not see the action", async () => {
    open("office");
    await screen.findByRole("link", { name: /Kitchen/ });
    expect(screen.queryByRole("button", { name: "Start from template" })).not.toBeInTheDocument();
  });
});

describe("Start from template review fixes (A6)", () => {
  it("shows a server 422 on body.name inline under Estimate name", async () => {
    open("owner", {
      [START]: () =>
        errorResponse(422, "validation_error", "internal text", {
          details: [{ field: "body.name", message: "internal text", code: "string_too_long" }],
        }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Start from template" }));
    await userEvent.click(await screen.findByRole("button", { name: /Kitchen remodel/ }));
    await userEvent.click(screen.getByRole("button", { name: "Create estimate" }));
    const message = await screen.findByText("Check this name.");
    expect(message).toHaveAttribute("id", "start-estimate-name-error");
    expect(screen.getByLabelText("Estimate name")).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText("internal text")).not.toBeInTheDocument();
  });
});
