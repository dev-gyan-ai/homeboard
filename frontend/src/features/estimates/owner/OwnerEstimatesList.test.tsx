import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { makeProject, projectId } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, makeEstimate, makeSummary } from "../header/testData";

const PROJECT = `GET /api/v1/projects/${projectId}`;
const LIST = `${PROJECT}/estimates`;
const CREATE = "POST /api/v1/estimates";

function stubProject(routes: Parameters<typeof stubApi>[0]) {
  return stubApi({
    [PROJECT]: () => jsonResponse(makeProject()),
    [`${PROJECT}/overview`]: () => jsonResponse({}),
    ...routes,
  });
}

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

describe("project Estimate tab list (S2-005 AC1, AC5, AC10, AC11)", () => {
  it("shows name, version, status, total and updated per estimate as links with 44 px targets", async () => {
    stubProject({
      [LIST]: () =>
        jsonResponse([
          makeSummary({ name: "Kitchen", grand_total: "12345.5", status: "sent", version: 2 }),
          makeSummary({
            id: "0198f0a0-0000-7000-8000-00000000e502",
            name: "Bath",
            grand_total: "0.00",
          }),
        ]),
    });
    renderRoute(`/projects/${projectId}/estimate`, signedInAs("project_manager"));
    const kitchen = await screen.findByRole("link", { name: /Kitchen/ });
    expect(kitchen).toHaveAttribute("href", `/estimates/${ESTIMATE_ID}`);
    expect(kitchen).toHaveClass("min-h-11");
    expect(within(kitchen).getByText("v2")).toBeInTheDocument();
    expect(within(kitchen).getByText("Sent")).toBeInTheDocument();
    expect(within(kitchen).getByText("$12,345.50")).toBeInTheDocument();
    expect(within(kitchen).getByText(/Updated Dec 12, 2026/)).toBeInTheDocument();
    const bath = screen.getByRole("link", { name: /Bath/ });
    expect(within(bath).getByText("$0.00")).toBeInTheDocument();
    const list = kitchen.closest("ul");
    expect(list).not.toBeNull();
    expect(within(list as HTMLElement).getAllByRole("listitem")).toHaveLength(2);
  });

  it("an empty list shows 'No estimates yet' with Create estimate for a project manager", async () => {
    stubProject({ [LIST]: () => jsonResponse([]) });
    renderRoute(`/projects/${projectId}/estimate`, signedInAs("project_manager"));
    expect(await screen.findByText("No estimates yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create estimate" })).toBeInTheDocument();
  });

  it("Office sees the empty state and the list without any create control", async () => {
    stubProject({ [LIST]: () => jsonResponse([makeSummary()]) });
    const first = renderRoute(`/projects/${projectId}/estimate`, signedInAs("office"));
    expect(await screen.findByRole("link", { name: /Kitchen/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create estimate" })).not.toBeInTheDocument();
    first.unmount();
    stubProject({ [LIST]: () => jsonResponse([]) });
    renderRoute(`/projects/${projectId}/estimate`, signedInAs("office"));
    expect(await screen.findByText("No estimates yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create estimate" })).not.toBeInTheDocument();
  });

  it("a failed load shows an error with Try again", async () => {
    let fail = true;
    stubProject({
      [LIST]: () =>
        fail ? errorResponse(500, "server_error", "boom") : jsonResponse([makeSummary()]),
    });
    renderRoute(`/projects/${projectId}/estimate`, signedInAs("owner"));
    expect(await screen.findByText("We couldn't load the estimates.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: /Kitchen/ })).toBeInTheDocument();
  });
});

describe("Create estimate dialog (S2-005 AC1, AC10)", () => {
  it("defaults the name to Estimate, posts the project owner and opens the editor", async () => {
    let body: Record<string, unknown> = {};
    stubProject({
      [LIST]: () => jsonResponse([]),
      [CREATE]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(
          makeEstimate({ owner: { type: "project", id: projectId, name: "P", archived: false } }),
          201,
        );
      },
      [`GET /api/v1/estimates/${ESTIMATE_ID}`]: () => jsonResponse(makeEstimate()),
    });
    const { router } = renderRoute(`/projects/${projectId}/estimate`, signedInAs("owner"));
    await userEvent.click(await screen.findByRole("button", { name: "Create estimate" }));
    const name = await screen.findByLabelText("Name");
    expect(name).toHaveValue("Estimate");
    await userEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: "Create estimate" }),
    );
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/estimates/${ESTIMATE_ID}`);
    });
    expect(body).toEqual({ name: "Estimate", lead_id: null, project_id: projectId });
  });

  it("rejects an empty or 121-character name before sending", async () => {
    const api = stubProject({ [LIST]: () => jsonResponse([]) });
    renderRoute(`/projects/${projectId}/estimate`, signedInAs("owner"));
    await userEvent.click(await screen.findByRole("button", { name: "Create estimate" }));
    const name = await screen.findByLabelText("Name");
    const submit = () =>
      userEvent.click(
        within(screen.getByRole("dialog")).getByRole("button", { name: "Create estimate" }),
      );
    await userEvent.clear(name);
    await submit();
    expect(await screen.findByText("Enter a name for this estimate")).toBeInTheDocument();
    await userEvent.type(name, "x".repeat(121));
    await submit();
    expect(await screen.findByText("Use at most 120 characters")).toBeInTheDocument();
    expect(api.count(CREATE)).toBe(0);
  });

  it("a failed create shows plain text and does not navigate", async () => {
    stubProject({
      [LIST]: () => jsonResponse([]),
      [CREATE]: () => errorResponse(404, "not_found", "Project 123 not found"),
    });
    const { router } = renderRoute(`/projects/${projectId}/estimate`, signedInAs("owner"));
    await userEvent.click(await screen.findByRole("button", { name: "Create estimate" }));
    await userEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", { name: "Create estimate" }),
    );
    expect(
      await screen.findByText("This estimate, lead or project is no longer available."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Project 123/)).not.toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/projects/${projectId}/estimate`);
  });
});
