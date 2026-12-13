import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, OWNER_LEAD_ID, makeEstimate } from "../header/testData";
import type { Estimate } from "../header/queries";
import { makeSheet } from "../sheet/testData";

const GET = `GET /api/v1/estimates/${ESTIMATE_ID}`;
const PATCH = `PATCH /api/v1/estimates/${ESTIMATE_ID}`;
const DELETE = `DELETE /api/v1/estimates/${ESTIMATE_ID}`;
const GET_SHEET = `GET /api/v1/estimates/${ESTIMATE_ID}/sheet`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function open(estimate: Estimate, role: "owner" | "office" | "project_manager", extra = {}) {
  const api = stubApi({
    [GET]: () => jsonResponse(estimate),
    [GET_SHEET]: () => jsonResponse({ ...makeSheet(), estimate }),
    ...extra,
  });
  const result = renderRoute(`/estimates/${ESTIMATE_ID}`, signedInAs(role));
  return { api, ...result };
}

describe("estimate editor header (S2-005 AC6, AC7, AC8)", () => {
  it("shows the name, owner link, status and an editable form for a draft", async () => {
    open(makeEstimate(), "project_manager");
    expect(await screen.findByRole("heading", { level: 1, name: "Kitchen" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Lead: Dana kitchen" })).toHaveAttribute(
      "href",
      `/leads/${OWNER_LEAD_ID}`,
    );
    expect(screen.getByText("Draft")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Kitchen");
    expect(screen.getByLabelText("Global markup")).toHaveValue("10.00");
    expect(screen.getByRole("button", { name: "Archive" })).toBeInTheDocument();
  });

  it("links a project-owned estimate to the project's Estimate tab", async () => {
    open(
      makeEstimate({ owner: { type: "project", id: "p-1", name: "Oak St", archived: false } }),
      "owner",
    );
    expect(await screen.findByRole("link", { name: "Project: Oak St" })).toHaveAttribute(
      "href",
      "/projects/p-1/estimate",
    );
  });

  it("is read-only text for Office and has no Archive or Save", async () => {
    open(makeEstimate({ editable: false }), "office");
    await screen.findByRole("heading", { level: 1, name: "Kitchen" });
    expect(screen.getByTestId("estimate-header-readonly")).toHaveTextContent("10.00%");
    expect(screen.queryByLabelText("Name")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save changes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
  });

  it("a sent estimate is read-only and cannot be archived", async () => {
    open(makeEstimate({ status: "sent", editable: false }), "owner");
    await screen.findByRole("heading", { level: 1, name: "Kitchen" });
    expect(screen.queryByLabelText("Name")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
  });

  it("saves only changed fields and always sends base_version from lock_version", async () => {
    let body: Record<string, unknown> = {};
    let current = makeEstimate();
    const { api } = open(makeEstimate(), "owner", {
      [GET]: () => jsonResponse(current),
      [GET_SHEET]: () => jsonResponse({ ...makeSheet(), estimate: current }),
      [PATCH]: async (request: Request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        current = makeEstimate({ name: "Kitchen 2", lock_version: 4 });
        return jsonResponse(current);
      },
    });
    const name = await screen.findByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "Kitchen 2");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(api.count(PATCH)).toBe(1);
    });
    expect(body).toEqual({ name: "Kitchen 2", base_version: 3 });
    expect(await screen.findByRole("heading", { level: 1, name: "Kitchen 2" })).toBeInTheDocument();
  });

  it("validates the markup like the server (2 decimals, at most 999.99)", async () => {
    const { api } = open(makeEstimate(), "owner");
    const markup = await screen.findByLabelText("Global markup");
    await userEvent.clear(markup);
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Enter a percent like 12.50")).toBeInTheDocument();
    expect(api.count(PATCH)).toBe(0);
  });

  it("a stale save shows the reload toast with a Reload action that refetches", async () => {
    const error = vi.spyOn(toast, "error");
    const { api } = open(makeEstimate(), "owner", {
      [PATCH]: () => errorResponse(409, "estimate_stale", "internal: lock mismatch"),
    });
    const name = await screen.findByLabelText("Name");
    await userEvent.type(name, "!");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(error).toHaveBeenCalledTimes(1);
    });
    const [message, options] = error.mock.calls[0] ?? [];
    expect(message).toBe("This estimate changed, reload to continue");
    const action = options?.action;
    if (!action || typeof action !== "object" || !("onClick" in action)) {
      throw new Error("expected a Reload action");
    }
    expect(action.label).toBe("Reload");
    const before = api.count(GET);
    action.onClick(new MouseEvent("click") as never);
    await waitFor(() => {
      expect(api.count(GET)).toBeGreaterThan(before);
    });
  });

  it("a locked estimate shows plain wording, not the server text", async () => {
    open(makeEstimate(), "owner", {
      [PATCH]: () => errorResponse(409, "estimate_locked", "raw locked text"),
    });
    await userEvent.type(await screen.findByLabelText("Name"), "!");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(
      await screen.findByText("This estimate has been sent, so its details can't be changed."),
    ).toBeInTheDocument();
    expect(screen.queryByText("raw locked text")).not.toBeInTheDocument();
  });

  it("archives a draft v1 after confirming and returns to the owner", async () => {
    const { api, router } = open(makeEstimate(), "owner", {
      [DELETE]: () => noContent(),
      [`GET /api/v1/leads/${OWNER_LEAD_ID}`]: () => errorResponse(404, "not_found", "x"),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Archive" }));
    await userEvent.click(await screen.findByRole("button", { name: "Archive estimate" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/leads/${OWNER_LEAD_ID}`);
    });
    const call = api.calls.find((c) => c.key === DELETE);
    expect(new URL(call?.request.url ?? "").searchParams.get("base_version")).toBe("3");
  });

  it("a refused archive shows plain wording and stays on the page", async () => {
    open(makeEstimate(), "owner", {
      [DELETE]: () => errorResponse(409, "estimate_not_archivable", "raw"),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Archive" }));
    await userEvent.click(await screen.findByRole("button", { name: "Archive estimate" }));
    expect(
      await screen.findByText(
        "This estimate or an earlier version was sent, so it can't be archived.",
      ),
    ).toBeInTheDocument();
  });

  it("shows not found for an estimate that is gone", async () => {
    stubApi({ [GET]: () => errorResponse(404, "not_found", "nope") });
    renderRoute(`/estimates/${ESTIMATE_ID}`, signedInAs("owner"));
    expect(await screen.findByText("Estimate not found")).toBeInTheDocument();
  });
});
