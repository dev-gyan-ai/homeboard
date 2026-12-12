import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { ApiError, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders } from "@/features/orgs/queries";
import { projectKeys } from "../api";

/** A project's team and clients (S1-009). Field users get clients without email or company. */
export type ProjectPeople = components["schemas"]["ProjectPeopleOut"];
export type ProjectTeamMember = components["schemas"]["TeamMemberOnProject"];
export type ProjectClient = components["schemas"]["ProjectClientOut"];

export const peopleKeys = {
  /** Under the project's detail key, so any project-wide invalidation refreshes it too. */
  people: (orgId: string, projectId: string) =>
    [...projectKeys.detail(orgId, projectId), "people"] as const,
};

export function projectPeopleQuery(orgId: string, projectId: string) {
  return queryOptions({
    queryKey: peopleKeys.people(orgId, projectId),
    queryFn: async (): Promise<ProjectPeople> =>
      unwrapJson(
        await api.GET("/api/v1/projects/{project_id}/people", {
          params: { path: { project_id: projectId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

function useOrgId(): string {
  return useRouteContext({ from: "/_builder" }).orgId;
}

export function useProjectPeople(projectId: string) {
  const orgId = useOrgId();
  return useQuery(projectPeopleQuery(orgId, projectId));
}

/** Store the fresh people, then refresh every project query (list rows show names too). */
function usePeopleWritten(projectId: string) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return (people: ProjectPeople) => {
    queryClient.setQueryData(peopleKeys.people(orgId, projectId), people);
    void queryClient.invalidateQueries({ queryKey: projectKeys.all(orgId) });
  };
}

/** After a failed write the server state may have moved on (someone else changed the team). */
function usePeopleFailed(projectId: string) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: peopleKeys.people(orgId, projectId) });
  };
}

export function useAddTeamMembers(projectId: string) {
  const orgId = useOrgId();
  const written = usePeopleWritten(projectId);
  const failed = usePeopleFailed(projectId);
  return useMutation({
    mutationFn: async (userIds: string[]): Promise<ProjectPeople> =>
      unwrapJson(
        await api.POST("/api/v1/projects/{project_id}/team", {
          params: { path: { project_id: projectId } },
          body: { user_ids: userIds },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: written,
    onError: failed,
  });
}

export function useRemoveTeamMember(projectId: string) {
  const orgId = useOrgId();
  const written = usePeopleWritten(projectId);
  const failed = usePeopleFailed(projectId);
  return useMutation({
    mutationFn: async (userId: string): Promise<ProjectPeople> =>
      unwrapJson(
        await api.DELETE("/api/v1/projects/{project_id}/team/{user_id}", {
          params: { path: { project_id: projectId, user_id: userId } },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: written,
    onError: failed,
  });
}

export function useAddClient(projectId: string) {
  const orgId = useOrgId();
  const written = usePeopleWritten(projectId);
  const failed = usePeopleFailed(projectId);
  return useMutation({
    mutationFn: async (contactId: string): Promise<ProjectPeople> =>
      unwrapJson(
        await api.POST("/api/v1/projects/{project_id}/clients", {
          params: { path: { project_id: projectId } },
          body: { contact_id: contactId },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: written,
    onError: failed,
  });
}

export function useRemoveClient(projectId: string) {
  const orgId = useOrgId();
  const written = usePeopleWritten(projectId);
  const failed = usePeopleFailed(projectId);
  return useMutation({
    mutationFn: async (contactId: string): Promise<ProjectPeople> =>
      unwrapJson(
        await api.DELETE("/api/v1/projects/{project_id}/clients/{contact_id}", {
          params: { path: { project_id: projectId, contact_id: contactId } },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: written,
    onError: failed,
  });
}

/** Plain wording for a failed team or client change: never the raw server text. */
export function peopleErrorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return "We couldn't save the change. Please try again.";
  switch (err.code) {
    case "last_project_manager":
      return "Add another Owner or Project Manager to this project before removing this person.";
    case "contact_not_client":
      return "Only contacts of type Client can be added as clients.";
    case "contact_archived":
      return "This contact is archived. Restore it or choose another contact.";
    case "not_a_team_member":
      return "Someone you picked is no longer on your team. Refresh and try again.";
    default:
      break;
  }
  if (err.status === 403) return "You don't have permission to change the people on this project.";
  if (err.status === 404)
    return "That person or project is no longer available. Refresh and try again.";
  if (err.status === 429) return "Too many attempts. Try again in a minute.";
  return "We couldn't save the change. Please try again.";
}
