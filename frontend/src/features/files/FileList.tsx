import { FileTextIcon, FolderOpenIcon, SearchXIcon } from "lucide-react";
import { ApiError } from "@/api/errors";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentOrg } from "@/features/orgs/hooks";
import { flattenPages } from "@/lib/pagination";
import { DESKTOP_QUERY, useMediaQuery } from "@/lib/useMediaQuery";
import { useFileList } from "./api";
import { FileCard } from "./FileCard";
import { FileRow } from "./FileRow";
import { useFilesSearch, useSetFilesSearch } from "./filesSearch";
import { UploadButton } from "./upload/UploadButton";

export const EMPTY_FILES_MESSAGE = "No files yet. Upload plans, permits or photos.";

function LoadingFiles() {
  return (
    <div aria-busy="true" className="flex flex-col gap-2">
      <p className="sr-only">Loading files…</p>
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className="h-16 w-full rounded-xl" />
      ))}
    </div>
  );
}

/**
 * The project's files, newest first, with search and type filter from the URL (AC4): a table
 * from `md` up, cards on a phone (AC11). Empty, loading and error states included (AC12).
 */
export function FileList({ projectId, canUpload }: { projectId: string; canUpload: boolean }) {
  const search = useFilesSearch();
  const setSearch = useSetFilesSearch();
  const desktop = useMediaQuery(DESKTOP_QUERY);
  const timeZone = useCurrentOrg().data?.timezone;
  const filters = {
    ...(search.folder ? { folder: search.folder } : {}),
    ...(search.q ? { q: search.q } : {}),
    ...(search.kind ? { kind: search.kind } : {}),
  };
  const list = useFileList(projectId, filters);

  if (list.isPending) return <LoadingFiles />;
  if (list.isError) {
    const gone = list.error instanceof ApiError && list.error.status === 404;
    return (
      <Alert variant="destructive">
        <AlertDescription className="flex flex-col items-start gap-3">
          <span>
            {gone
              ? "This project doesn't exist or you don't have access to it."
              : "Couldn't load the files. Check your connection and try again."}
          </span>
          {gone ? null : (
            <Button type="button" variant="outline" onClick={() => void list.refetch()}>
              Try again
            </Button>
          )}
        </AlertDescription>
      </Alert>
    );
  }

  const files = flattenPages(list.data);
  if (files.length === 0) {
    if (search.q || search.kind) {
      return (
        <EmptyState icon={SearchXIcon} title="No files match your search.">
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setSearch({ q: undefined, kind: undefined });
            }}
          >
            Clear search
          </Button>
        </EmptyState>
      );
    }
    return (
      <EmptyState
        icon={search.folder ? FolderOpenIcon : FileTextIcon}
        title={search.folder ? "This folder is empty" : EMPTY_FILES_MESSAGE}
        action={canUpload ? <UploadButton label="Upload files" /> : undefined}
      />
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-3">
      {desktop ? (
        <Table className="table-fixed">
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead className="w-24">Size</TableHead>
              <TableHead className="w-40">Uploaded by</TableHead>
              <TableHead className="w-48">Uploaded</TableHead>
              <TableHead className="w-16">
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {files.map((file) => (
              <FileRow key={file.id} file={file} siblings={files} timeZone={timeZone} />
            ))}
          </TableBody>
        </Table>
      ) : (
        <ul aria-label="Files" className="flex min-w-0 flex-col gap-2">
          {files.map((file) => (
            <FileCard key={file.id} file={file} siblings={files} timeZone={timeZone} />
          ))}
        </ul>
      )}
      <LoadMoreButton
        hasNextPage={list.hasNextPage}
        isFetchingNextPage={list.isFetchingNextPage}
        onLoadMore={() => void list.fetchNextPage()}
        label="Load more files"
      />
    </div>
  );
}
