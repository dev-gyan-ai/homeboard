import { FileTextIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { DESKTOP_QUERY, useMediaQuery } from "@/lib/useMediaQuery";
import { useOrgId } from "./api";
import { FileList } from "./FileList";
import { useFilesSearch } from "./filesSearch";
import { FilesToolbar } from "./FilesToolbar";
import { FolderNav } from "./folders/FolderNav";
import { FileOpenerProvider } from "./media/FileOpenerProvider";
import { PHOTOS_VIEW_ENABLED, PhotosView } from "./media/PhotosView";
import { DropZone } from "./upload/DropZone";
import { UploadButton } from "./upload/UploadButton";
import { UploadInputs } from "./upload/UploadInputs";
import { UploadPanel } from "./upload/UploadPanel";
import { useUploadQueue } from "./upload/uploadQueue";
import { UploadQueueProvider } from "./upload/UploadQueueProvider";

/**
 * The project's Files tab (S1-011): upload (picker, camera, drag and drop), per-file progress,
 * and the file list. The upload queue lives here, so uploads continue while the list scrolls
 * or filters change. Frozen after S1-011: S1-012/S1-013 fill the slots (FolderNav, PhotosView,
 * FileThumb, FileBadges, FileRowMenuExtras, FileOpenerProvider).
 */
export function FilesTab({ projectId }: { projectId: string }) {
  const orgId = useOrgId();
  const canManage = usePermission(PERM.FILES_MANAGE);
  if (!canManage) {
    return (
      <section aria-labelledby="files-heading" className="flex min-w-0 flex-col gap-4">
        <h2 id="files-heading" className="text-xl font-semibold">
          Files
        </h2>
        <EmptyState icon={FileTextIcon} title="You don't have access to project files." />
      </section>
    );
  }
  return (
    // Keyed by organization: a switch never carries uploads or links across companies.
    <UploadQueueProvider key={orgId}>
      <FileOpenerProvider>
        <FilesTabContent projectId={projectId} />
      </FileOpenerProvider>
    </UploadQueueProvider>
  );
}

function FilesTabContent({ projectId }: { projectId: string }) {
  const { folder, view } = useFilesSearch();
  const { enqueue } = useUploadQueue();
  const desktop = useMediaQuery(DESKTOP_QUERY);
  const photos = PHOTOS_VIEW_ENABLED && view === "photos";

  return (
    <UploadInputs projectId={projectId} folderId={folder}>
      <DropZone
        enabled={desktop}
        onFiles={(files) => {
          enqueue(files, { projectId, folderId: folder });
        }}
      >
        {/* Bottom padding below md keeps the floating Upload button off the last card. */}
        <section
          aria-labelledby="files-heading"
          className="flex min-w-0 flex-col gap-4 pb-24 md:pb-0"
        >
          <div className="flex min-w-0 items-center justify-between gap-2">
            <h2 id="files-heading" className="text-xl font-semibold">
              Files
            </h2>
            <UploadButton floating />
          </div>
          <FilesToolbar />
          <UploadPanel />
          <FolderNav projectId={projectId} folderId={folder} />
          {photos ? (
            <PhotosView projectId={projectId} folderId={folder} />
          ) : (
            <FileList projectId={projectId} canUpload />
          )}
        </section>
      </DropZone>
    </UploadInputs>
  );
}
