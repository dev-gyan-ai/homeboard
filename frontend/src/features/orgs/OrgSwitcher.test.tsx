import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { currentOrg, meWith, membership, orgA, orgB } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ACTIVE_ORG_KEY, getActiveOrgId, setActiveOrgId } from "./activeOrg";
import { orgKeys } from "./queries";

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });
const twoOrgs = meWith([membership(orgA), membership(orgB, "field")], orgA.id);

function banner() {
  return within(screen.getByRole("banner"));
}

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

describe("OrgSwitcher (AC10)", () => {
  it("switching calls activate, clears ['org'] queries, stores the ID and shows the new company", async () => {
    setActiveOrgId(orgA.id);
    const stub = stubApi({
      "GET /api/health": health,
      [`POST /api/v1/organizations/${orgB.id}/activate`]: noContent,
      "GET /api/v1/organizations/current": () => jsonResponse(currentOrg(orgB, "field")),
    });
    const user = userEvent.setup();
    const { queryClient } = renderRoute("/", {
      me: twoOrgs,
      currentOrgs: [currentOrg(orgA)],
    });
    // A tenant query of the old company that must not survive the switch.
    queryClient.setQueryData([...orgKeys.org(orgA.id), "projects"], ["secret project"]);

    await user.click(await screen.findByRole("button", { name: /Switch company/ }));
    const menu = await screen.findByRole("menu");
    await user.click(within(menu).getByRole("menuitem", { name: /Birch Homes/ }));

    await waitFor(() => {
      expect(banner().getByText(orgB.name)).toBeInTheDocument();
    });
    expect(banner().getByText("Field")).toBeInTheDocument();
    expect(stub.count(`POST /api/v1/organizations/${orgB.id}/activate`)).toBe(1);
    expect(getActiveOrgId()).toBe(orgB.id);
    expect(localStorage.getItem(ACTIVE_ORG_KEY)).toBe(orgB.id);
    expect(queryClient.getQueryData([...orgKeys.org(orgA.id), "projects"])).toBeUndefined();
    const current = stub.calls.find((c) => c.key === "GET /api/v1/organizations/current");
    expect(current?.request.headers.get("X-Organization-Id")).toBe(orgB.id);
  });

  it("keeps the current company and toasts plain wording when the switch fails", async () => {
    setActiveOrgId(orgA.id);
    stubApi({
      "GET /api/health": health,
      [`POST /api/v1/organizations/${orgB.id}/activate`]: () =>
        errorResponse(500, "internal_error", "Traceback…"),
    });
    const user = userEvent.setup();
    renderRoute("/", { me: twoOrgs, currentOrgs: [currentOrg(orgA)] });
    await user.click(await screen.findByRole("button", { name: /Switch company/ }));
    await user.click(await screen.findByRole("menuitem", { name: /Birch Homes/ }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith("We couldn't switch companies. Please try again.");
    });
    expect(getActiveOrgId()).toBe(orgA.id);
    expect(banner().getByText(orgA.name)).toBeInTheDocument();
  });

  it("on a 404 says the company is gone and refreshes the membership list", async () => {
    setActiveOrgId(orgA.id);
    const stub = stubApi({
      "GET /api/health": health,
      [`POST /api/v1/organizations/${orgB.id}/activate`]: () =>
        errorResponse(404, "not_found", "Organization not found."),
      "GET /api/v1/auth/me": () => jsonResponse(meWith([membership(orgA)], orgA.id)),
    });
    const user = userEvent.setup();
    renderRoute("/", { me: twoOrgs, currentOrgs: [currentOrg(orgA)] });
    await user.click(await screen.findByRole("button", { name: /Switch company/ }));
    await user.click(await screen.findByRole("menuitem", { name: /Birch Homes/ }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith("That company is no longer available to you.");
    });
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /Switch company/ })).not.toBeInTheDocument();
    });
    expect(stub.count("GET /api/v1/auth/me")).toBe(1);
    expect(getActiveOrgId()).toBe(orgA.id);
  });

  it("shows no switcher with a single membership", async () => {
    stubApi({ "GET /api/health": health });
    renderRoute("/");
    await screen.findByRole("heading", { name: "Dashboard" });
    expect(screen.queryByRole("button", { name: /Switch company/ })).not.toBeInTheDocument();
  });

  it("works inside the mobile navigation sheet", async () => {
    setActiveOrgId(orgA.id);
    const stub = stubApi({
      "GET /api/health": health,
      [`POST /api/v1/organizations/${orgB.id}/activate`]: noContent,
      "GET /api/v1/organizations/current": () => jsonResponse(currentOrg(orgB, "field")),
    });
    const user = userEvent.setup();
    renderRoute("/", { me: twoOrgs, currentOrgs: [currentOrg(orgA)] });
    await user.click(await screen.findByRole("button", { name: "Open menu" }));
    const sheet = await screen.findByRole("dialog");
    await user.click(within(sheet).getByRole("button", { name: /Switch company/ }));
    await user.click(await screen.findByRole("menuitem", { name: /Birch Homes/ }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(banner().getByText(orgB.name)).toBeInTheDocument();
    });
    expect(stub.count(`POST /api/v1/organizations/${orgB.id}/activate`)).toBe(1);
  });
});
