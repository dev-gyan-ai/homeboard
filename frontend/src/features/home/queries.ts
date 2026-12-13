import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";

export type LeadsSummary = components["schemas"]["LeadsSummaryOut"];
export type FollowUpsDue = components["schemas"]["FollowUpsDueOut"];
export type ActiveJob = components["schemas"]["ActiveJobOut"];
export type ActiveJobs = components["schemas"]["ActiveJobsOut"];
export type GettingStarted = components["schemas"]["GettingStartedOut"];

/** One key per card under `["org", orgId, "dashboard"]`, so each card loads and fails alone. */
export const dashboardKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "dashboard"] as const,
  card: (orgId: string, card: string) => [...dashboardKeys.all(orgId), card] as const,
};

function useOrgId(): string {
  return useRouteContext({ from: "/_builder" }).orgId;
}

/** `enabled` is the card's permission: without it the endpoint is never called (S1-014 AC1/AC2). */
export function useLeadsSummary(enabled: boolean) {
  const orgId = useOrgId();
  return useQuery({
    queryKey: dashboardKeys.card(orgId, "leads-summary"),
    queryFn: async (): Promise<LeadsSummary> =>
      unwrapJson(await api.GET("/api/v1/dashboard/leads-summary", { headers: orgHeaders(orgId) })),
    enabled,
    retry: false,
  });
}

export function useFollowUpsDue(enabled: boolean) {
  const orgId = useOrgId();
  return useQuery({
    queryKey: dashboardKeys.card(orgId, "follow-ups"),
    queryFn: async (): Promise<FollowUpsDue> =>
      unwrapJson(await api.GET("/api/v1/dashboard/follow-ups", { headers: orgHeaders(orgId) })),
    enabled,
    retry: false,
  });
}

export function useActiveJobs(enabled: boolean) {
  const orgId = useOrgId();
  return useQuery({
    queryKey: dashboardKeys.card(orgId, "active-jobs"),
    queryFn: async (): Promise<ActiveJobs> =>
      unwrapJson(await api.GET("/api/v1/dashboard/active-jobs", { headers: orgHeaders(orgId) })),
    enabled,
    retry: false,
  });
}

export function useGettingStarted(enabled: boolean) {
  const orgId = useOrgId();
  return useQuery({
    queryKey: dashboardKeys.card(orgId, "getting-started"),
    queryFn: async (): Promise<GettingStarted> =>
      unwrapJson(
        await api.GET("/api/v1/dashboard/getting-started", { headers: orgHeaders(orgId) }),
      ),
    enabled,
    retry: false,
  });
}
