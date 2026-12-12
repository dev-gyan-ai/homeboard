import { useQueryClient } from "@tanstack/react-query";
import { useBlocker } from "@tanstack/react-router";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { completeUpload, createUploads, filesKeys, useOrgId } from "../api";
import { putToStorage } from "./putToStorage";
import { UploadEngine } from "./uploadEngine";
import {
  ACTIVE_STATUSES,
  UploadQueueContext,
  type EnqueueOptions,
  type UploadItem,
  type UploadQueue,
} from "./uploadQueue";

export const LEAVE_WHILE_UPLOADING =
  "Files are still uploading. Leave this page and cancel those uploads?";

/**
 * Holds the Files tab's upload queue (S1-011). It lives in `FilesTab`, so uploads keep going
 * while the list scrolls, re-renders or changes filters. Leaving the page while files upload
 * asks first (in-app navigation and closing the tab); unmounting stops every upload.
 */
export function UploadQueueProvider({ children }: { children: ReactNode }) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  const [items, setItems] = useState<UploadItem[]>([]);
  const [batchError, setBatchError] = useState<string | null>(null);

  const [engine] = useState(
    () =>
      new UploadEngine({
        requestTickets: (projectId, folderId, files) =>
          createUploads(orgId, projectId, files, folderId),
        put: (ticket, file, onProgress, signal) =>
          putToStorage(ticket.upload.url, ticket.upload.headers, file, { onProgress, signal }),
        complete: (fileId) => completeUpload(orgId, fileId),
        onChange: setItems,
        onUploaded: (projectId) => {
          void queryClient.invalidateQueries({ queryKey: filesKeys.project(orgId, projectId) });
        },
      }),
  );

  useEffect(() => {
    engine.resume();
    return () => {
      engine.dispose();
    };
  }, [engine]);

  const busy = items.some((item) => ACTIVE_STATUSES.has(item.status));

  useBlocker({
    // Changing the search or filters stays on this page and keeps the uploads.
    shouldBlockFn: ({ current, next }) =>
      current.pathname !== next.pathname && !window.confirm(LEAVE_WHILE_UPLOADING),
    enableBeforeUnload: busy,
    disabled: !busy,
  });

  const enqueue = useCallback(
    (files: readonly File[], opts: EnqueueOptions) => {
      setBatchError(engine.enqueue(files, opts));
    },
    [engine],
  );

  const value = useMemo<UploadQueue>(
    () => ({
      items,
      batchError,
      busy,
      enqueue,
      retry: (id) => {
        engine.retry(id);
      },
      cancel: (id) => {
        engine.cancel(id);
      },
      dismiss: (id) => {
        engine.dismiss(id);
      },
      clearFinished: () => {
        engine.clearFinished();
      },
      dismissBatchError: () => {
        setBatchError(null);
      },
    }),
    [items, batchError, busy, enqueue, engine],
  );

  return <UploadQueueContext.Provider value={value}>{children}</UploadQueueContext.Provider>;
}
