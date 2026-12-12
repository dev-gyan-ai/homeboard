import { queryOptions, useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";

/** One teammate (Owner, Project Manager, Field or Office): never an email address. */
export type TeamMember = components["schemas"]["TeamMemberOut"];

export const teamKeys = {
  list: (orgId: string) => [...orgKeys.org(orgId), "team"] as const,
};

export function teamMembersQuery(orgId: string) {
  return queryOptions({
    queryKey: teamKeys.list(orgId),
    queryFn: async (): Promise<TeamMember[]> =>
      unwrapJson(
        await api.GET("/api/v1/organizations/current/members", { headers: orgHeaders(orgId) }),
      ),
    staleTime: 5 * 60_000,
  });
}

/**
 * The active organization's team, sorted by name (S1-001 AC6). Pickers store `user_id`, not the
 * membership `id`.
 */
export function useTeamMembers() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery(teamMembersQuery(orgId));
}
