import { queryOptions } from "@tanstack/react-query";
import { api, ORG_HEADER } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";

export type CurrentOrg = components["schemas"]["CurrentOrganizationOut"];
export type Membership = components["schemas"]["MembershipSummary"];

/**
 * Query-key convention (S0-007): every tenant query key starts with `["org", orgId, ...]`, so a
 * switch can drop all of them with `removeQueries({ queryKey: orgKeys.all })` and a screen can
 * never show another organization's cached data.
 */
export const orgKeys = {
  all: ["org"] as const,
  org: (orgId: string) => ["org", orgId] as const,
  current: (orgId: string) => ["org", orgId, "current"] as const,
};

/** Tenant requests bound to one organization send its header explicitly (it wins over the tab default). */
export function orgHeaders(orgId: string): Record<string, string> {
  return { [ORG_HEADER]: orgId };
}

export function currentOrgQuery(orgId: string) {
  return queryOptions({
    queryKey: orgKeys.current(orgId),
    queryFn: async (): Promise<CurrentOrg> =>
      unwrapJson(await api.GET("/api/v1/organizations/current", { headers: orgHeaders(orgId) })),
    retry: false,
    staleTime: 60_000,
  });
}
