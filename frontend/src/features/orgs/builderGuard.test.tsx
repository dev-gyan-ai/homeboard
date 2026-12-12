import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { currentOrg, meWith, membership, orgA, orgB } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { consoleIssues } from "@/test/console";
import { ACTIVE_ORG_KEY, getActiveOrgId, setActiveOrgId } from "./activeOrg";

const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

/** Answers GET /organizations/current from the X-Organization-Id header. */
function currentFor(...orgs: { id: string; name: string }[]) {
  return (request: Request) => {
    const id = request.headers.get("X-Organization-Id");
    const org = orgs.find((o) => o.id === id);
    return org
      ? jsonResponse(currentOrg(org))
      : errorResponse(404, "not_found", "Organization not found.");
  };
}

function banner() {
  return within(screen.getByRole("banner"));
}

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

describe("_builder guard: no organization (AC1)", () => {
  it("sends a signed-in user with no memberships to Create your company", async () => {
    stubApi({ "GET /api/health": health });
    const { router } = renderRoute("/", { me: meWith([]) });
    expect(await screen.findByRole("heading", { name: "Create your company" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/onboarding/company");
    expect(getActiveOrgId()).toBeNull();
  });
});

describe("_builder guard: picking the active organization (AC5)", () => {
  it("opens the only membership without asking and sends its ID as X-Organization-Id", async () => {
    const stub = stubApi({
      "GET /api/health": health,
      "GET /api/v1/organizations/current": currentFor(orgA),
    });
    const { router } = renderRoute("/", {
      me: meWith([membership(orgA)]),
      currentOrgs: "fetch",
    });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
    expect(banner().getByText(orgA.name)).toBeInTheDocument();
    expect(getActiveOrgId()).toBe(orgA.id);
    expect(localStorage.getItem(ACTIVE_ORG_KEY)).toBe(orgA.id);
    const current = stub.calls.find((c) => c.key === "GET /api/v1/organizations/current");
    expect(current?.request.headers.get("X-Organization-Id")).toBe(orgA.id);
    // Other requests carry the tab's organization too.
    const healthCall = stub.calls.find((c) => c.key === "GET /api/health");
    expect(healthCall?.request.headers.get("X-Organization-Id")).toBe(orgA.id);
  });

  it("with two memberships and nothing remembered, shows /select-organization and returns after a pick", async () => {
    const stub = stubApi({
      "GET /api/health": health,
      "GET /api/v1/organizations/current": currentFor(orgA, orgB),
      [`POST /api/v1/organizations/${orgB.id}/activate`]: noContent,
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/?tab=2", {
      me: meWith([membership(orgA), membership(orgB, "project_manager")]),
      currentOrgs: "fetch",
    });

    expect(await screen.findByRole("heading", { name: "Choose a company" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/select-organization");
    expect(router.state.location.search).toEqual({ redirect: "/?tab=2" });
    expect(stub.count("GET /api/v1/organizations/current")).toBe(0);

    const pick = screen.getByRole("button", { name: /Birch Homes/ });
    expect(pick).toHaveTextContent("Project Manager");
    await user.click(pick);

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
    expect(router.state.location.search).toEqual({ tab: 2 });
    expect(stub.count(`POST /api/v1/organizations/${orgB.id}/activate`)).toBe(1);
    expect(localStorage.getItem(ACTIVE_ORG_KEY)).toBe(orgB.id);
    expect(banner().getByText(orgB.name)).toBeInTheDocument();
  });

  it("reuses a stored choice that is still a membership", async () => {
    setActiveOrgId(orgB.id);
    stubApi({
      "GET /api/health": health,
      "GET /api/v1/organizations/current": currentFor(orgA, orgB),
    });
    const { router } = renderRoute("/", {
      me: meWith([membership(orgA), membership(orgB)], orgA.id),
      currentOrgs: "fetch",
    });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
    expect(banner().getByText(orgB.name)).toBeInTheDocument();
  });

  it("uses the server's remembered default when nothing is stored on this device", async () => {
    stubApi({
      "GET /api/health": health,
      "GET /api/v1/organizations/current": currentFor(orgA, orgB),
    });
    renderRoute("/", {
      me: meWith([membership(orgA), membership(orgB)], orgB.id),
      currentOrgs: "fetch",
    });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(banner().getByText(orgB.name)).toBeInTheDocument();
    expect(getActiveOrgId()).toBe(orgB.id);
  });

  it("ignores a stored ID that is no longer a membership", async () => {
    localStorage.setItem(ACTIVE_ORG_KEY, "0198f0a0-0000-7000-8000-0000000000ff");
    stubApi({
      "GET /api/health": health,
      "GET /api/v1/organizations/current": currentFor(orgA),
    });
    renderRoute("/", { me: meWith([membership(orgA)]), currentOrgs: "fetch" });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(getActiveOrgId()).toBe(orgA.id);
  });

  it("on a 404 clears the stored organization, refetches /me and re-runs the guard", async () => {
    setActiveOrgId(orgB.id); // removed from B since the last visit
    const stub = stubApi({
      "GET /api/health": health,
      "GET /api/v1/organizations/current": currentFor(orgA),
      "GET /api/v1/auth/me": () => jsonResponse(meWith([membership(orgA)], orgA.id)),
    });
    renderRoute("/", {
      me: meWith([membership(orgA), membership(orgB)], orgB.id),
      currentOrgs: "fetch",
    });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(banner().getByText(orgA.name)).toBeInTheDocument();
    expect(getActiveOrgId()).toBe(orgA.id);
    expect(stub.count("GET /api/v1/auth/me")).toBe(1);
  });

  it("does not loop when the organization is still 404 after refetching /me", async () => {
    const stub = stubApi({
      "GET /api/health": health,
      "GET /api/v1/organizations/current": currentFor(),
      "GET /api/v1/auth/me": () => jsonResponse(meWith([membership(orgA)], orgA.id)),
    });
    renderRoute("/", { me: meWith([membership(orgA)], orgA.id), currentOrgs: "fetch" });
    expect(
      await screen.findByRole("heading", { name: "Something went wrong" }),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(stub.count("GET /api/v1/organizations/current")).toBe(2);
    });
    expect(stub.count("GET /api/v1/auth/me")).toBe(1);
    expect(getActiveOrgId()).toBeNull();
    consoleIssues.length = 0; // React logs the route error caught by the error boundary on purpose
  });
});
