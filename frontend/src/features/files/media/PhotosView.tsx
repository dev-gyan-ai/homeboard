import { useQueryClient } from "@tanstack/react-query";
import { CameraIcon, ImageIcon } from "lucide-react";
import { useEffect, useMemo, useRef, type Ref } from "react";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentOrg } from "@/features/orgs/hooks";
import { flattenPages } from "@/lib/pagination";
import { useOrgId } from "../api";
import { useSetFilesSearch } from "../filesSearch";
import { flatten } from "../folders/folderTree";
import { useFolders } from "../folders/api";
import type { FileOut } from "../types";
import { useUploadQueue } from "../upload/uploadQueue";
import { mediaKeys, usePhotos } from "./api";
import { dayHeading, groupByDay, todayIn } from "./photoDays";
import { useFileOpener } from "./fileOpener";
import { FileThumb } from "./FileThumb";

/** The List/Photos toggle in the Files toolbar and the photo grid are live (S1-013). */
export const PHOTOS_VIEW_ENABLED: boolean = true;

export const EMPTY_PHOTOS_MESSAGE = "No photos yet. Take the first one.";
export const EMPTY_FOLDER_PHOTOS_MESSAGE = "No photos in this folder";

/**
 * The project's photos as a grid under date headings, newest day first (S1-013 AC4): three
 * columns on a phone, more on wide screens. Pages load as the end of the grid scrolls into view
 * (AC5); "Take photo" opens the camera and uploads with the same rules as any file (AC6).
 */
export function PhotosView({
  projectId,
  folderId,
}: {
  projectId: string;
  folderId: string | undefined;
}) {
  const photos = usePhotos(projectId, folderId);
  const opener = useFileOpener();
  const timeZone = useCurrentOrg().data?.timezone;
  const loaded = useMemo(() => flattenPages(photos.data), [photos.data]);
  const files = useMemo<FileOut[]>(() => loaded.map((p) => p.file), [loaded]);
  const groups = useMemo(() => groupByDay(loaded), [loaded]);
  const today = todayIn(timeZone);
  useRefreshWhenUploadsFinish(projectId);
  const camera = useRef<HTMLInputElement>(null);
  const openCamera = () => {
    camera.current?.click();
  };

  const { hasNextPage, isFetchingNextPage, fetchNextPage } = photos;
  const sentinel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = sentinel.current;
    if (!node || !hasNextPage || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting) && !isFetchingNextPage) {
          void fetchNextPage();
        }
      },
      { rootMargin: "600px 0px" },
    );
    observer.observe(node);
    return () => {
      observer.disconnect();
    };
  }, [hasNextPage, isFetchingNextPage, fetchNextPage, loaded.length]);

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <CameraInput ref={camera} projectId={projectId} folderId={folderId} />
      <PhotosToolbar folderId={folderId} projectId={projectId} onTakePhoto={openCamera} />
      {photos.isPending ? (
        <div aria-busy="true" className="grid grid-cols-3 gap-1 sm:grid-cols-4 lg:grid-cols-6">
          <p className="sr-only">Loading photos…</p>
          {Array.from({ length: 9 }, (_, i) => (
            <Skeleton key={i} className="aspect-square w-full rounded-md" />
          ))}
        </div>
      ) : photos.isError ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-col items-start gap-3">
            <span>Couldn&apos;t load the photos. Check your connection and try again.</span>
            <Button type="button" variant="outline" onClick={() => void photos.refetch()}>
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : loaded.length === 0 ? (
        <EmptyState
          icon={ImageIcon}
          title={folderId ? EMPTY_FOLDER_PHOTOS_MESSAGE : EMPTY_PHOTOS_MESSAGE}
          action={folderId ? undefined : <TakePhotoButton onClick={openCamera} />}
        />
      ) : (
        <>
          {groups.map((group) => (
            <section
              key={group.day}
              aria-labelledby={`photos-day-${group.day}`}
              className="flex min-w-0 flex-col gap-2 [content-visibility:auto]"
            >
              <h3 id={`photos-day-${group.day}`} className="text-sm font-semibold">
                {dayHeading(group.day, today)}
              </h3>
              <ul className="grid grid-cols-3 gap-1 sm:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6">
                {group.photos.map((photo) => (
                  <li key={photo.id} className="min-w-0">
                    <button
                      type="button"
                      data-file-id={photo.file.id}
                      aria-label={photo.file.name}
                      title={photo.file.name}
                      className="block w-full rounded-md outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                      onClick={() => {
                        opener.open(photo.file, files);
                      }}
                    >
                      <FileThumb file={photo.file} size="grid" />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          <div ref={sentinel} aria-hidden="true" className="h-px" />
          <LoadMoreButton
            hasNextPage={hasNextPage}
            isFetchingNextPage={isFetchingNextPage}
            onLoadMore={() => void fetchNextPage()}
            label="Load more photos"
          />
        </>
      )}
    </div>
  );
}

function PhotosToolbar({
  projectId,
  folderId,
  onTakePhoto,
}: {
  projectId: string;
  folderId: string | undefined;
  onTakePhoto: () => void;
}) {
  const setSearch = useSetFilesSearch();
  const folders = useFolders(projectId);
  const rows = flatten(folders.data ?? []);
  return (
    <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
      <div className="flex min-w-0 items-center gap-2">
        <Label htmlFor="photos-folder" className="shrink-0">
          Folder
        </Label>
        <select
          id="photos-folder"
          className="h-11 min-w-0 flex-1 rounded-md border border-input bg-background px-3 text-base outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:flex-none md:text-sm"
          value={folderId ?? ""}
          onChange={(event) => {
            setSearch({ folder: event.target.value || undefined });
          }}
        >
          <option value="">All photos</option>
          {rows.map(({ folder, level }) => (
            <option key={folder.id} value={folder.id}>
              {`${"  ".repeat(level)}${folder.name}`}
            </option>
          ))}
        </select>
      </div>
      <TakePhotoButton onClick={onTakePhoto} />
    </div>
  );
}

function TakePhotoButton({ onClick }: { onClick: () => void }) {
  return (
    <Button type="button" className="h-11" onClick={onClick}>
      <CameraIcon aria-hidden="true" />
      Take photo
    </Button>
  );
}

/** The camera (S1-013 AC6): a hidden `capture` input; its files go to the upload queue. */
function CameraInput({
  ref,
  projectId,
  folderId,
}: {
  ref: Ref<HTMLInputElement>;
  projectId: string;
  folderId: string | undefined;
}) {
  const { enqueue } = useUploadQueue();
  return (
    <input
      ref={ref}
      type="file"
      accept="image/*"
      capture="environment"
      hidden
      aria-label="Camera"
      data-testid="photos-camera"
      onChange={(event) => {
        const picked = Array.from(event.target.files ?? []);
        event.target.value = "";
        if (picked.length > 0) enqueue(picked, { projectId, folderId });
      }}
    />
  );
}

/**
 * The upload queue refreshes the files lists when a file finishes; this refreshes the photo
 * grid too, so a new picture appears at the top of today's group (S1-013 AC6).
 */
function useRefreshWhenUploadsFinish(projectId: string) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  const { items } = useUploadQueue();
  const done = items.filter(
    (item) => item.projectId === projectId && item.status === "done",
  ).length;
  const seen = useRef(done);
  useEffect(() => {
    if (done > seen.current) {
      void queryClient.invalidateQueries({ queryKey: mediaKeys.photosOfProject(orgId, projectId) });
    }
    seen.current = done;
  }, [done, orgId, projectId, queryClient]);
}
