import type { ReactNode } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { renderHook } from "@testing-library/react";
import { vi } from "vitest";
import { currentOrg, orgA } from "@/test/orgs";
import { createTestQueryClient } from "@/test/render";
import { usePermission } from "./hooks";
import { currentOrgQuery } from "./queries";

// usePermission reads the organization ID from the _builder route context.
vi.mock("@tanstack/react-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@tanstack/react-router")>();
  return { ...actual, useRouteContext: () => ({ orgId: orgA.id }) };
});

function wrapperWith(permissions: string[] | null) {
  const queryClient = createTestQueryClient();
  if (permissions) {
    queryClient.setQueryData(
      currentOrgQuery(orgA.id).queryKey,
      currentOrg(orgA, "field", permissions),
    );
  }
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

describe("usePermission", () => {
  it("is true only for permissions the role holds in the active organization", () => {
    const wrapper = wrapperWith(["app.access", "schedule.edit"]);
    expect(renderHook(() => usePermission("schedule.edit"), { wrapper }).result.current).toBe(true);
    expect(renderHook(() => usePermission("financials.view"), { wrapper }).result.current).toBe(
      false,
    );
  });

  it("is false while the organization is not loaded", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => undefined)),
    );
    const wrapper = wrapperWith(null);
    expect(renderHook(() => usePermission("app.access"), { wrapper }).result.current).toBe(false);
  });
});
