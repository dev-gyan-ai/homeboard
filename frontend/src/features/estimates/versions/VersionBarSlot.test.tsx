import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { currentOrg, membership, meWith, orgA, signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, makeEstimate } from "../header/testData";
import type { Estimate } from "../header/queries";
import { makeSheet } from "../sheet/testData";
import type { EstimateVersion } from "./queries";

const NEW_ID = "0198f0a0-0000-7000-8000-00000000e502";
const base = `/api/v1/estimates/${ESTIMATE_ID}`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function version(n: number, overrides: Partial<EstimateVersion> = {}): EstimateVersion {
  return {
    id: n === 1 ? ESTIMATE_ID : `0198f0a0-0000-7000-8000-00000000e5${String(n).padStart(2, "0")}`,
    version: n,
    status: "superseded",
    is_latest: false,
    grand_total: "1000.00",
    delta_from_previous: n === 1 ? null : "0.00",
    created_at: "2026-12-12T15:00:00Z",
    created_by: { id: "u-1", display_name: "Ada Builder" },
    sent_at: null,
    accepted_at: null,
    ...overrides,
  };
}

function open(
  estimate: Estimate,
  role: "owner" | "office" | "project_manager" = "owner",
  versions: EstimateVersion[] = [version(1, { status: estimate.status, is_latest: true })],
  extra: Parameters<typeof stubApi>[0] = {},
) {
  const api = stubApi({
    [`GET ${base}`]: () => jsonResponse(estimate),
    [`GET ${base}/sheet`]: () => jsonResponse({ ...makeSheet(), estimate }),
    [`GET ${base}/versions`]: () => jsonResponse(versions),
    [`GET /api/v1/estimates/${NEW_ID}`]: () =>
      jsonResponse(makeEstimate({ id: NEW_ID, version: 2 })),
    [`GET /api/v1/estimates/${NEW_ID}/sheet`]: () =>
      jsonResponse({ ...makeSheet(), estimate: makeEstimate({ id: NEW_ID, version: 2 }) }),
    [`GET /api/v1/estimates/${NEW_ID}/versions`]: () => jsonResponse(versions),
    ...extra,
  });
  const result = renderRoute(`/estimates/${ESTIMATE_ID}`, signedInAs(role));
  return { api, ...result };
}

async function openStatusMenu() {
  await userEvent.click(await screen.findByRole("button", { name: "Status" }));
}

async function body(api: ReturnType<typeof stubApi>, key: string) {
  const call = api.calls.find((c) => c.key === key);
  return call ? ((await call.request.clone().json()) as unknown) : undefined;
}

describe("version bar (S2-009 AC5, AC11, AC12)", () => {
  it("shows 'v2 of 3 · Draft' from the version list", async () => {
    open(makeEstimate({ version: 2 }), "owner", [
      version(1),
      version(2, { status: "draft", is_latest: false }),
      version(3, { status: "draft", is_latest: true }),
    ]);
    expect(await screen.findByText("v2 of 3 · Draft")).toBeInTheDocument();
  });

  it("shows v1 of 1 for a single version", async () => {
    open(makeEstimate());
    expect(await screen.findByText("v1 of 1 · Draft")).toBeInTheDocument();
  });

  it("offers only Mark as sent on a Draft, sends base_version and needs no confirmation", async () => {
    const sent = makeEstimate({ status: "sent", editable: false, lock_version: 4 });
    const { api } = open(makeEstimate(), "owner", undefined, {
      [`POST ${base}/mark-sent`]: () => jsonResponse(sent),
    });
    await openStatusMenu();
    expect(screen.getAllByRole("menuitem")).toHaveLength(1);
    await userEvent.click(screen.getByRole("menuitem", { name: "Mark as sent" }));
    await waitFor(() => {
      expect(api.count(`POST ${base}/mark-sent`)).toBe(1);
    });
    expect(await body(api, `POST ${base}/mark-sent`)).toEqual({ base_version: 3 });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("offers Accept, Reopen and New version on a Sent estimate", async () => {
    open(makeEstimate({ status: "sent", editable: false }));
    await openStatusMenu();
    expect(screen.getAllByRole("menuitem").map((i) => i.textContent)).toEqual([
      "Mark as accepted",
      "Reopen as draft",
      "Create new version",
    ]);
    expect(screen.getByRole("menuitem", { name: "Reopen as draft" })).toHaveClass("min-h-11");
  });

  it("asks before accepting and only then posts", async () => {
    const { api } = open(makeEstimate({ status: "sent", editable: false }), "owner", undefined, {
      [`POST ${base}/mark-accepted`]: () =>
        jsonResponse(makeEstimate({ status: "accepted", editable: false })),
    });
    await openStatusMenu();
    await userEvent.click(screen.getByRole("menuitem", { name: "Mark as accepted" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "Accepting locks this estimate. Later changes go through change orders.",
    );
    expect(api.count(`POST ${base}/mark-accepted`)).toBe(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Mark as accepted" }));
    await waitFor(() => {
      expect(api.count(`POST ${base}/mark-accepted`)).toBe(1);
    });
    expect(await body(api, `POST ${base}/mark-accepted`)).toEqual({ base_version: 3 });
  });

  it("cancelling the confirmation sends nothing", async () => {
    const { api } = open(makeEstimate({ status: "sent", editable: false }));
    await openStatusMenu();
    await userEvent.click(screen.getByRole("menuitem", { name: "Mark as accepted" }));
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(api.count(`POST ${base}/mark-accepted`)).toBe(0);
  });

  it("reopens a Sent estimate as a draft", async () => {
    const { api } = open(makeEstimate({ status: "sent", editable: false }), "owner", undefined, {
      [`POST ${base}/reopen`]: () => jsonResponse(makeEstimate()),
    });
    await openStatusMenu();
    await userEvent.click(screen.getByRole("menuitem", { name: "Reopen as draft" }));
    await waitFor(() => {
      expect(api.count(`POST ${base}/reopen`)).toBe(1);
    });
  });

  it("creates a new version after confirming and opens the new draft", async () => {
    const { api, router } = open(
      makeEstimate({ status: "sent", editable: false }),
      "project_manager",
      undefined,
      {
        [`POST ${base}/new-version`]: () =>
          jsonResponse(makeEstimate({ id: NEW_ID, version: 2 }), 201),
      },
    );
    await openStatusMenu();
    await userEvent.click(screen.getByRole("menuitem", { name: "Create new version" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("Superseded");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create new version" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/estimates/${NEW_ID}`);
    });
    expect(api.count(`POST ${base}/new-version`)).toBe(1);
  });

  it("shows plain wording when the server refuses the transition", async () => {
    open(makeEstimate(), "owner", undefined, {
      [`POST ${base}/mark-sent`]: () =>
        errorResponse(409, "invalid_transition", "A sent estimate can't be sent"),
    });
    await openStatusMenu();
    await userEvent.click(screen.getByRole("menuitem", { name: "Mark as sent" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This estimate has already changed status. Reload to see its current state.",
    );
  });

  it("an old version links to the latest and has no Status menu", async () => {
    const latest = version(2, { status: "draft", is_latest: true });
    open(makeEstimate({ status: "superseded", editable: false, is_latest: false }), "owner", [
      version(1),
      latest,
    ]);
    expect(await screen.findByText(/Viewing v1 \(Superseded\)/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Go to latest" })).toHaveAttribute(
      "href",
      `/estimates/${latest.id}`,
    );
    expect(screen.queryByRole("button", { name: "Status" })).not.toBeInTheDocument();
  });

  it("Office sees status and history but no actions", async () => {
    open(makeEstimate({ status: "sent", editable: false }), "office");
    expect(await screen.findByText("v1 of 1 · Sent")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "History" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Status" })).not.toBeInTheDocument();
  });

  it("an Accepted estimate offers no status actions", async () => {
    open(makeEstimate({ status: "accepted", editable: false }));
    expect(await screen.findByText("v1 of 1 · Accepted")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Status" })).not.toBeInTheDocument();
  });
});

describe("version bar without financials.view (S2-009 AC8)", () => {
  it("hides History and never loads versions or deltas", async () => {
    const estimate = makeEstimate({ status: "sent", editable: false });
    const api = stubApi({
      [`GET ${base}`]: () => jsonResponse(estimate),
      [`GET ${base}/sheet`]: () => jsonResponse({ ...makeSheet(), estimate }),
      [`GET ${base}/versions`]: () => jsonResponse([]),
    });
    renderRoute(`/estimates/${ESTIMATE_ID}`, {
      me: meWith([membership(orgA, "office")], orgA.id),
      currentOrgs: [currentOrg(orgA, "office", ["app.access", "estimates.manage"])],
    });
    expect(await screen.findByText("v1 · Sent")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "History" })).not.toBeInTheDocument();
    expect(api.count(`GET ${base}/versions`)).toBe(0);
  });
});

describe("sheet refetch failure after a saved change", () => {
  it("does not show the change as failed", async () => {
    let sheetCalls = 0;
    const estimate = makeEstimate();
    const { api } = open(estimate, "owner", undefined, {
      [`GET ${base}/sheet`]: () => {
        sheetCalls += 1;
        return sheetCalls === 1
          ? jsonResponse({ ...makeSheet(), estimate })
          : new Response("boom", { status: 500 });
      },
      [`POST ${base}/mark-sent`]: () =>
        jsonResponse(makeEstimate({ status: "sent", editable: false })),
    });
    await openStatusMenu();
    await userEvent.click(screen.getByRole("menuitem", { name: "Mark as sent" }));
    await waitFor(() => {
      expect(api.count(`POST ${base}/mark-sent`)).toBe(1);
    });
    await waitFor(() => {
      expect(sheetCalls).toBeGreaterThan(1);
    });
    expect(screen.queryByText(/couldn't change the status/)).not.toBeInTheDocument();
  });
});
