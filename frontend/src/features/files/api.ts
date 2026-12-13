import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { ApiError, unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import { pollWhilePending } from "./media/polling";
import type { FileKind, FileOut } from "./types";

export type UploadTicket = components["schemas"]["UploadTicketOut"];
export type SignedLink = components["schemas"]["SignedLinkOut"];

const PAGE_SIZE = 50;

export type FileListFilters = { folder?: string; q?: string; kind?: FileKind };

/**
 * Query keys (S1-011 design): every files list of a project sits under `project`, so one
 * invalidation refreshes them all; a single file is `["org", orgId, "files", fileId]`.
 */
export const filesKeys = {
  project: (orgId: string, projectId: string) =>
    [...orgKeys.org(orgId), "projects", projectId, "files"] as const,
  list: (orgId: string, projectId: string, filters: FileListFilters) =>
    [...filesKeys.project(orgId, projectId), filters] as const,
  file: (orgId: string, fileId: string) => [...orgKeys.org(orgId), "files", fileId] as const,
};

export function useOrgId(): string {
  return useRouteContext({ from: "/_builder" }).orgId;
}

/** The project's ready files, newest first, a page at a time (AC4). */
export function useFileList(projectId: string, filters: FileListFilters, enabled = true) {
  const orgId = useOrgId();
  return useInfiniteQuery({
    queryKey: filesKeys.list(orgId, projectId, filters),
    queryFn: async ({ pageParam }) =>
      unwrapJson(
        await api.GET("/api/v1/projects/{project_id}/files", {
          params: {
            path: { project_id: projectId },
            query: {
              folder_id: filters.folder ?? null,
              q: filters.q ?? null,
              kind: filters.kind ?? null,
              cursor: pageParam ?? null,
              limit: PAGE_SIZE,
            },
          },
          headers: orgHeaders(orgId),
        }),
      ),
    ...cursorPageParams,
    enabled,
    // S1-013: thumbnails are made in the background; poll while any is still pending.
    refetchInterval: (query) => pollWhilePending(query.state.data),
  });
}

/** Asks for one presigned PUT per file (one request per batch). */
export async function createUploads(
  orgId: string,
  projectId: string,
  files: readonly { name: string; size: number; type: string }[],
  folderId: string | undefined,
): Promise<UploadTicket[]> {
  const out = unwrapJson(
    await api.POST("/api/v1/projects/{project_id}/files/uploads", {
      params: { path: { project_id: projectId } },
      body: {
        folder_id: folderId ?? null,
        files: files.map((f) => ({
          name: f.name,
          size_bytes: f.size,
          declared_type: f.type || null,
        })),
      },
      headers: orgHeaders(orgId),
    }),
  );
  if (out.uploads.length !== files.length) {
    throw new ApiError({
      status: 200,
      message: "The server returned the wrong number of uploads.",
      body: undefined,
    });
  }
  return out.uploads;
}

/** Tells the server the object is in storage; only then is the file listed (AC2). */
export async function completeUpload(orgId: string, fileId: string): Promise<FileOut> {
  return unwrapJson(
    await api.POST("/api/v1/files/{id}/complete", {
      params: { path: { id: fileId } },
      headers: orgHeaders(orgId),
    }),
  );
}

/** A short-lived signed link (AC5). `inline` opens PDFs and safe images in the browser. */
export async function getDownloadLink(
  orgId: string,
  fileId: string,
  inline: boolean,
): Promise<SignedLink> {
  return unwrapJson(
    await api.GET("/api/v1/files/{id}/download-link", {
      params: { path: { id: fileId }, query: { inline } },
      headers: orgHeaders(orgId),
    }),
  );
}

export function useRenameFile(file: FileOut) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) =>
      unwrapJson(
        await api.PATCH("/api/v1/files/{id}", {
          params: { path: { id: file.id } },
          body: { name },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async (updated) => {
      queryClient.setQueryData(filesKeys.file(orgId, updated.id), updated);
      await queryClient.invalidateQueries({ queryKey: filesKeys.project(orgId, file.project_id) });
    },
  });
}

export function useRemoveFile(file: FileOut) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      unwrap(
        await api.DELETE("/api/v1/files/{id}", {
          params: { path: { id: file.id } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: async () => {
      queryClient.removeQueries({ queryKey: filesKeys.file(orgId, file.id) });
      await queryClient.invalidateQueries({ queryKey: filesKeys.project(orgId, file.project_id) });
    },
  });
}

/** Plain wording for a failed file request (never the server's raw text). */
export function fileActionError(err: unknown, action: string): string {
  if (err instanceof ApiError) {
    if (err.status === 404) return "This file no longer exists. Refresh the list.";
    if (err.status === 403) return `You don't have permission to ${action} files.`;
    if (err.status === 429) return "Too many requests. Wait a minute and try again.";
    if (err.status === 503) return "File storage is unavailable right now. Try again in a minute.";
  }
  return `Couldn't ${action} the file. Check your connection and try again.`;
}
