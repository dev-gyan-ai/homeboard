import { queryOptions, useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders } from "@/features/orgs/queries";
import { projectKeys } from "../api";

export type ProjectOverviewData = components["schemas"]["ProjectOverviewOut"];
export type ProjectTimeline = components["schemas"]["ProjectTimelineOut"];

/**
 * Under the project's detail key, so the S1-008 project mutations and the S1-009 people
 * mutations (which invalidate `["org", orgId, "projects"]`) refresh the dashboard too.
 */
export const overviewKey = (orgId: string, projectId: string) =>
  [...projectKeys.detail(orgId, projectId), "overview"] as const;

export function projectOverviewQuery(orgId: string, projectId: string) {
  return queryOptions({
    queryKey: overviewKey(orgId, projectId),
    queryFn: async (): Promise<ProjectOverviewData> =>
      unwrapJson(
        await api.GET("/api/v1/projects/{project_id}/overview", {
          params: { path: { project_id: projectId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

export function useProjectOverview(projectId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery(projectOverviewQuery(orgId, projectId));
}
