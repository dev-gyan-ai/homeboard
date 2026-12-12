import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render } from "@testing-library/react";
import { meQuery, type Me } from "@/features/auth/meQuery";
import { currentOrgQuery, type CurrentOrg } from "@/features/orgs/queries";
import { createAppRouter } from "@/router";

export function createTestQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
}

export const testOrgId = "0198f0a0-0000-7000-8000-0000000000a1";

export const testMe: Me = {
  user: {
    id: "0198f0a0-0000-7000-8000-000000000001",
    email: "ada@example.com",
    name: "Ada Builder",
    email_verified: true,
    has_password: true,
  },
  memberships: [{ organization_id: testOrgId, organization_name: "Ada Builds", role: "owner" }],
  default_organization_id: testOrgId,
};

export const testCurrentOrg: CurrentOrg = {
  id: testOrgId,
  name: "Ada Builds",
  role: "owner",
  permissions: ["app.access", "financials.view", "members.manage"],
  timezone: "America/New_York",
};

/**
 * Renders the app at `path`. Signed in by default (the cache is seeded with `testMe` and the
 * current organization); pass `me: null` for anonymous, "fetch" to load from the stubbed API.
 * `currentOrgs` seeds `["org", id, "current"]` per organization; pass "fetch" to load them.
 */
export function renderRoute(
  path: string,
  options: { me?: Me | null | "fetch"; currentOrgs?: CurrentOrg[] | "fetch" } = {},
) {
  const queryClient = createTestQueryClient();
  const me = options.me === undefined ? testMe : options.me;
  if (me !== "fetch") queryClient.setQueryData(meQuery.queryKey, me);
  const currentOrgs = options.currentOrgs ?? [testCurrentOrg];
  if (currentOrgs !== "fetch") {
    for (const org of currentOrgs) queryClient.setQueryData(currentOrgQuery(org.id).queryKey, org);
  }
  const router = createAppRouter(queryClient, createMemoryHistory({ initialEntries: [path] }));
  const result = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { ...result, router, queryClient };
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}
