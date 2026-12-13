import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { makeProject, projectId } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import { makeEstimate } from "../header/testData";
import { makeLeadItem, LEAD_ID } from "@/features/leads/testData";
import { LIST, makeListItem, makeListPage } from "./testData";

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function stubAll(extra: Parameters<typeof stubApi>[0] = {}) {
  return stubApi({
    [LIST]: () => jsonResponse(makeListPage([makeListItem()])),
    "GET /api/v1/leads": () =>
      jsonResponse({
        items: [makeLeadItem()],
        next_cursor: null,
        total_count: 1,
        open_estimated_value_total: "0.00",
      }),
    "GET /api/v1/projects": () => jsonResponse({ items: [makeProject()], next_cursor: null }),
    ...extra,
  });
}

describe("New estimate from the list (S2-013 AC4)", () => {
  it("searches leads, creates the estimate on the chosen lead and opens the editor", async () => {
    const api = stubAll({
      "POST /api/v1/estimates": () => jsonResponse(makeEstimate({ name: "Estimate" }), 201),
      [`GET /api/v1/estimates/${makeEstimate().id}`]: () => jsonResponse(makeEstimate()),
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/estimates", signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "New estimate" }));
    const dialog = await screen.findByRole("dialog", { name: "New estimate" });
    await user.type(within(dialog).getByLabelText("Search leads by name"), "dana");
    await waitFor(() => {
      const call = api.calls.filter((c) => c.key === "GET /api/v1/leads").at(-1);
      expect(new URL(call?.request.url ?? "http://x").searchParams.get("q")).toBe("dana");
    });
    await user.click(await within(dialog).findByRole("button", { name: /Dana kitchen/ }));
    await user.click(await screen.findByRole("button", { name: "Create estimate" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/estimates/${makeEstimate().id}`);
    });
    const post = api.calls.find((c) => c.key === "POST /api/v1/estimates");
    expect(await post?.request.json()).toMatchObject({ lead_id: LEAD_ID, project_id: null });
  });

  it("can pick a project instead", async () => {
    const api = stubAll({
      "POST /api/v1/estimates": () => jsonResponse(makeEstimate({ name: "Estimate" }), 201),
      [`GET /api/v1/estimates/${makeEstimate().id}`]: () => jsonResponse(makeEstimate()),
    });
    const user = userEvent.setup();
    renderRoute("/estimates", signedInAs("project_manager"));
    await user.click(await screen.findByRole("button", { name: "New estimate" }));
    const dialog = await screen.findByRole("dialog", { name: "New estimate" });
    await user.click(within(dialog).getByRole("button", { name: "Project" }));
    await user.click(await within(dialog).findByRole("button", { name: /Oak Street kitchen/ }));
    await user.click(await screen.findByRole("button", { name: "Create estimate" }));
    await waitFor(() => {
      expect(api.calls.some((c) => c.key === "POST /api/v1/estimates")).toBe(true);
    });
    const post = api.calls.find((c) => c.key === "POST /api/v1/estimates");
    expect(await post?.request.json()).toMatchObject({ project_id: projectId, lead_id: null });
  });
});
