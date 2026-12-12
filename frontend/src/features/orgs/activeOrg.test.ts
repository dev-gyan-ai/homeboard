import { vi } from "vitest";
import { api } from "@/api/client";
import { noContent, stubApi } from "@/test/api";
import { orgA, orgB } from "@/test/orgs";
import { createTestQueryClient, testCurrentOrg } from "@/test/render";
import { ACTIVE_ORG_KEY, getActiveOrgId, installActiveOrgSync, setActiveOrgId } from "./activeOrg";
import { roleLabel } from "./permissions";
import { currentOrgQuery, orgKeys } from "./queries";

describe("active organization store", () => {
  it("remembers the choice on this device and clears it", () => {
    setActiveOrgId(orgA.id);
    expect(getActiveOrgId()).toBe(orgA.id);
    expect(localStorage.getItem(ACTIVE_ORG_KEY)).toBe(orgA.id);
    setActiveOrgId(null);
    expect(getActiveOrgId()).toBeNull();
    expect(localStorage.getItem(ACTIVE_ORG_KEY)).toBeNull();
  });

  it("falls back to the device's stored choice before this tab picked one", () => {
    localStorage.setItem(ACTIVE_ORG_KEY, orgB.id);
    expect(getActiveOrgId()).toBe(orgB.id);
  });

  it("keeps working in memory when storage is blocked", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("blocked", "SecurityError");
    });
    setActiveOrgId(orgA.id);
    expect(getActiveOrgId()).toBe(orgA.id);
  });

  it("reloads when another tab switches organization, but not for unrelated keys", () => {
    const reload = vi.fn();
    const uninstall = installActiveOrgSync(reload);
    setActiveOrgId(orgA.id);
    window.dispatchEvent(new StorageEvent("storage", { key: "other", newValue: "x" }));
    window.dispatchEvent(new StorageEvent("storage", { key: ACTIVE_ORG_KEY, newValue: orgA.id }));
    expect(reload).not.toHaveBeenCalled();
    window.dispatchEvent(new StorageEvent("storage", { key: ACTIVE_ORG_KEY, newValue: orgB.id }));
    expect(reload).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new StorageEvent("storage", { key: ACTIVE_ORG_KEY, newValue: null }));
    expect(reload).toHaveBeenCalledTimes(2);
    uninstall();
  });

  it("does not reload a tab that has no organization yet (sign-in, onboarding)", () => {
    const reload = vi.fn();
    const uninstall = installActiveOrgSync(reload);
    window.dispatchEvent(new StorageEvent("storage", { key: ACTIVE_ORG_KEY, newValue: orgB.id }));
    expect(reload).not.toHaveBeenCalled();
    uninstall();
  });

  it("uses this tab's choice even after another tab changes storage", async () => {
    setActiveOrgId(orgA.id);
    localStorage.setItem(ACTIVE_ORG_KEY, orgB.id); // another tab's write
    expect(getActiveOrgId()).toBe(orgA.id);
    const stub = stubApi({ "POST /api/v1/auth/sign-out": noContent });
    document.cookie = "csrf_token=tok; path=/";
    await api.POST("/api/v1/auth/sign-out");
    expect(stub.calls[0]?.request.headers.get("X-Organization-Id")).toBe(orgA.id);
  });
});

describe("X-Organization-Id middleware", () => {
  it("sends no header before an organization is chosen", async () => {
    const stub = stubApi({ "GET /api/v1/auth/me": noContent });
    await api.GET("/api/v1/auth/me");
    expect(stub.calls[0]?.request.headers.get("X-Organization-Id")).toBeNull();
  });

  it("adds the active organization to every request", async () => {
    setActiveOrgId(orgA.id);
    const stub = stubApi({ "GET /api/v1/auth/me": noContent });
    await api.GET("/api/v1/auth/me");
    expect(stub.calls[0]?.request.headers.get("X-Organization-Id")).toBe(orgA.id);
  });

  it("lets a query bound to one organization send its own header", async () => {
    setActiveOrgId(orgA.id);
    const stub = stubApi({
      "GET /api/v1/organizations/current": () =>
        new Response(JSON.stringify({ ...testCurrentOrg, id: orgB.id }), {
          headers: { "content-type": "application/json" },
        }),
    });
    const queryClient = createTestQueryClient();
    await queryClient.query(currentOrgQuery(orgB.id));
    expect(stub.calls[0]?.request.headers.get("X-Organization-Id")).toBe(orgB.id);
  });

  it("keys tenant queries by organization", () => {
    expect(currentOrgQuery(orgA.id).queryKey).toEqual(["org", orgA.id, "current"]);
    expect(orgKeys.all).toEqual(["org"]);
  });
});

describe("roleLabel", () => {
  it("names every role", () => {
    expect(
      (["owner", "project_manager", "field", "office", "client", "sub"] as const).map(roleLabel),
    ).toEqual(["Owner", "Project Manager", "Field", "Office", "Client", "Sub"]);
  });
});
