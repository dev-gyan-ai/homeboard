import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import { filesKeys, useOrgId } from "../api";
import { pollWhilePending } from "./polling";

export type FileView = components["schemas"]["FileViewOut"];
export type PhotoOut = components["schemas"]["PhotoOut"];

const PHOTO_PAGE_SIZE = 60;
/** Viewer links last 5 minutes; refetch a little before that. */
const VIEW_STALE_MS = 3 * 60 * 1000;

export const mediaKeys = {
  photosOfProject: (orgId: string, projectId: string) =>
    [...orgKeys.org(orgId), "projects", projectId, "photos"] as const,
  photos: (orgId: string, projectId: string, folderId: string | undefined) =>
    [...mediaKeys.photosOfProject(orgId, projectId), folderId ?? null] as const,
  view: (orgId: string, fileId: string) => [...filesKeys.file(orgId, fileId), "view"] as const,
};

/** Short-lived links to view one file (preview, PDF) and download it. */
export function useFileView(fileId: string) {
  const orgId = useOrgId();
  return useQuery({
    queryKey: mediaKeys.view(orgId, fileId),
    queryFn: async () =>
      unwrapJson(
        await api.GET("/api/v1/files/{id}/view", {
          params: { path: { id: fileId } },
          headers: orgHeaders(orgId),
        }),
      ),
    staleTime: VIEW_STALE_MS,
    gcTime: VIEW_STALE_MS,
    retry: false,
  });
}

/** The project's images, newest day first, a page at a time (S1-013 AC4, AC5). */
export function usePhotos(projectId: string, folderId: string | undefined) {
  const orgId = useOrgId();
  return useInfiniteQuery({
    queryKey: mediaKeys.photos(orgId, projectId, folderId),
    queryFn: async ({ pageParam }) =>
      unwrapJson(
        await api.GET("/api/v1/projects/{project_id}/photos", {
          params: {
            path: { project_id: projectId },
            query: {
              folder_id: folderId ?? null,
              cursor: pageParam ?? null,
              limit: PHOTO_PAGE_SIZE,
            },
          },
          headers: orgHeaders(orgId),
        }),
      ),
    ...cursorPageParams,
    refetchInterval: (query) => {
      const data = query.state.data;
      return pollWhilePending(
        data && { pages: data.pages.map((page) => ({ items: page.items.map((p) => p.file) })) },
      );
    },
  });
}
