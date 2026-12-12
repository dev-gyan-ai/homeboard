import {
  infiniteQueryOptions,
  queryOptions,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import type { Project, ProjectStatus } from "./options";

export type ProjectCreateBody = components["schemas"]["ProjectCreate"];
export type ProjectUpdateBody = components["schemas"]["ProjectUpdate"];

/** List filters sent to `GET /projects`; `status` undefined means the server default (not Closed). */
export type ProjectListParams = {
  status?: readonly ProjectStatus[] | undefined;
  q?: string | undefined;
  limit?: number | undefined;
};

export const PROJECTS_PAGE_SIZE = 25;

/**
 * Query keys (S1-008 design): everything under `["org", orgId, "projects"]`, so one
 * invalidation refreshes lists and details after any project write.
 */
export const projectKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "projects"] as const,
  list: (orgId: string, params: ProjectListParams) =>
    [...projectKeys.all(orgId), "list", params] as const,
  detail: (orgId: string, projectId: string) => [...projectKeys.all(orgId), projectId] as const,
};

function listQuery(params: ProjectListParams, cursor: string | undefined) {
  return {
    ...(params.status ? { status: [...params.status] } : {}),
    ...(params.q ? { q: params.q } : {}),
    ...(cursor ? { cursor } : {}),
    limit: params.limit ?? PROJECTS_PAGE_SIZE,
  };
}

export function projectsListQuery(orgId: string, params: ProjectListParams) {
  return infiniteQueryOptions({
    queryKey: projectKeys.list(orgId, params),
    queryFn: async ({ pageParam }) =>
      unwrapJson(
        await api.GET("/api/v1/projects", {
          params: { query: listQuery(params, pageParam) },
          headers: orgHeaders(orgId),
        }),
      ),
    ...cursorPageParams,
  });
}

export function projectQuery(orgId: string, projectId: string) {
  return queryOptions({
    queryKey: projectKeys.detail(orgId, projectId),
    queryFn: async (): Promise<Project> =>
      unwrapJson(
        await api.GET("/api/v1/projects/{id}", {
          params: { path: { id: projectId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

function useOrgId(): string {
  return useRouteContext({ from: "/_builder" }).orgId;
}

/** The project list with "Load more" (AC5). */
export function useProjectsList(params: ProjectListParams, options: { enabled?: boolean } = {}) {
  const orgId = useOrgId();
  return useInfiniteQuery({
    ...projectsListQuery(orgId, params),
    enabled: options.enabled ?? true,
  });
}

/** One project the user may see; a 404 means missing, archived, foreign or not assigned. */
export function useProject(projectId: string) {
  const orgId = useOrgId();
  return useQuery(projectQuery(orgId, projectId));
}

/** Store the fresh project, then refresh every project query (lists and other screens). */
function useProjectWritten() {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return (project: Project) => {
    queryClient.setQueryData(projectKeys.detail(orgId, project.id), project);
    void queryClient.invalidateQueries({ queryKey: projectKeys.all(orgId) });
  };
}

export function useCreateProject() {
  const orgId = useOrgId();
  const written = useProjectWritten();
  return useMutation({
    mutationFn: async (body: ProjectCreateBody): Promise<Project> =>
      unwrapJson(await api.POST("/api/v1/projects", { body, headers: orgHeaders(orgId) })),
    onSuccess: written,
  });
}

export function useUpdateProject(projectId: string) {
  const orgId = useOrgId();
  const written = useProjectWritten();
  return useMutation({
    mutationFn: async (body: ProjectUpdateBody): Promise<Project> =>
      unwrapJson(
        await api.PATCH("/api/v1/projects/{id}", {
          params: { path: { id: projectId } },
          body,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: written,
  });
}

export function useChangeProjectStatus(projectId: string) {
  const orgId = useOrgId();
  const written = useProjectWritten();
  return useMutation({
    mutationFn: async (status: ProjectStatus): Promise<Project> =>
      unwrapJson(
        await api.POST("/api/v1/projects/{id}/status", {
          params: { path: { id: projectId } },
          body: { status },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: written,
  });
}

/** Archive (soft delete, AC7): the project disappears from lists and its page becomes a 404. */
export function useArchiveProject(projectId: string) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<void> => {
      unwrap(
        await api.DELETE("/api/v1/projects/{id}", {
          params: { path: { id: projectId } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: projectKeys.detail(orgId, projectId), exact: true });
      void queryClient.invalidateQueries({ queryKey: projectKeys.all(orgId) });
    },
  });
}
