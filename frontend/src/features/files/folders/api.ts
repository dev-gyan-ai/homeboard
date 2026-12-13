import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { ApiError, errorDetails, unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { filesKeys, useOrgId } from "../api";
import type { FileOut } from "../types";

export type FolderOut = components["schemas"]["FolderOut"];
export type ShareImpact = components["schemas"]["ShareImpactOut"];
export type Audience = "client" | "sub";

/** The project's whole folder tree as one flat list (S1-012 design). */
export const folderKeys = {
  project: (orgId: string, projectId: string) =>
    [...orgKeys.org(orgId), "projects", projectId, "folders"] as const,
};

export function useFolders(projectId: string) {
  const orgId = useOrgId();
  return useQuery({
    queryKey: folderKeys.project(orgId, projectId),
    queryFn: async () =>
      unwrapJson(
        await api.GET("/api/v1/projects/{project_id}/folders", {
          params: { path: { project_id: projectId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

/** Folder and file lists both change when folders or placements change. */
function useRefreshAfterChange(projectId: string) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: folderKeys.project(orgId, projectId) }),
      queryClient.invalidateQueries({ queryKey: filesKeys.project(orgId, projectId) }),
    ]);
  };
}

export function useCreateFolder(projectId: string) {
  const orgId = useOrgId();
  const refresh = useRefreshAfterChange(projectId);
  return useMutation({
    mutationFn: async (input: { name: string; parentId: string | null }) =>
      unwrapJson(
        await api.POST("/api/v1/projects/{project_id}/folders", {
          params: { path: { project_id: projectId } },
          body: { name: input.name, parent_id: input.parentId },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: refresh,
  });
}

export type FolderChange = {
  name?: string;
  visible_to_client?: boolean;
  visible_to_subs?: boolean;
};

export function useUpdateFolder(projectId: string, folderId: string) {
  const orgId = useOrgId();
  const refresh = useRefreshAfterChange(projectId);
  return useMutation({
    mutationFn: async (change: FolderChange) =>
      unwrapJson(
        await api.PATCH("/api/v1/folders/{id}", {
          params: { path: { id: folderId } },
          body: change,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: refresh,
  });
}

export function useRemoveFolder(projectId: string, folderId: string) {
  const orgId = useOrgId();
  const refresh = useRefreshAfterChange(projectId);
  return useMutation({
    mutationFn: async () => {
      unwrap(
        await api.DELETE("/api/v1/folders/{id}", {
          params: { path: { id: folderId } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: refresh,
  });
}

/** How many files inside a folder are shared already (shown before turning sharing on). */
export function useShareImpact(folderId: string, audience: Audience, enabled: boolean) {
  const orgId = useOrgId();
  return useQuery({
    queryKey: [...orgKeys.org(orgId), "folders", folderId, "share-impact", audience] as const,
    queryFn: async () =>
      unwrapJson(
        await api.GET("/api/v1/folders/{id}/share-impact", {
          params: { path: { id: folderId }, query: { audience } },
          headers: orgHeaders(orgId),
        }),
      ),
    enabled,
    gcTime: 0,
  });
}

export function useMoveFile(projectId: string) {
  const orgId = useOrgId();
  const refresh = useRefreshAfterChange(projectId);
  return useMutation({
    mutationFn: async (input: { fileId: string; folderId: string | null }) =>
      unwrapJson(
        await api.POST("/api/v1/files/{id}/move", {
          params: { path: { id: input.fileId } },
          body: { folder_id: input.folderId },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: refresh,
  });
}

export function useSetFileSharing(file: FileOut) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (change: { visible_to_client?: boolean; visible_to_subs?: boolean }) =>
      unwrapJson(
        await api.PATCH("/api/v1/files/{id}/sharing", {
          params: { path: { id: file.id } },
          body: change,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async (updated) => {
      queryClient.setQueryData(filesKeys.file(orgId, updated.id), updated);
      await queryClient.invalidateQueries({ queryKey: filesKeys.project(orgId, file.project_id) });
    },
  });
}

/** The server's own wording for a folder name problem, or undefined if it isn't one. */
export function folderNameError(err: unknown): string | undefined {
  if (!(err instanceof ApiError) || err.status !== 422) return undefined;
  return errorDetails(err).find((d) => d.field === "body.name")?.message;
}

/** Plain wording for a failed folder request. 422 messages come from the server (plain text). */
export function folderActionError(err: unknown, action: string): string {
  if (err instanceof ApiError) {
    if (err.status === 404) return "This folder no longer exists. Refresh the list.";
    if (err.status === 403) return `You don't have permission to ${action}.`;
    if (err.status === 422 && err.code === "folder_not_empty") return err.message;
    if (err.status === 422 && err.code === "folder_too_deep") return err.message;
    if (err.status === 429) return "Too many requests. Wait a minute and try again.";
  }
  return `Couldn't ${action}. Check your connection and try again.`;
}
