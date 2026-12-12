import { createContext, useContext } from "react";

/**
 * Per-file states (S1-011 design): rejected before upload (AC3), queued, uploading (%),
 * finishing (the server confirms), done, failed ("Upload failed" + Retry, AC2).
 */
export type UploadStatus = "rejected" | "queued" | "uploading" | "finishing" | "done" | "failed";

export type UploadItem = {
  id: string;
  name: string;
  size: number;
  projectId: string;
  status: UploadStatus;
  /** 0..1 while uploading. */
  progress: number;
  /** Why it was rejected or failed, in plain words. */
  message?: string;
};

export type EnqueueOptions = { projectId: string; folderId?: string | undefined };

export type UploadQueue = {
  items: readonly UploadItem[];
  /** A batch-level refusal (more than 20 files), shown until the next pick or dismissal. */
  batchError: string | null;
  /** Checks, then uploads, each file of the batch. S1-013's camera button calls this too. */
  enqueue: (files: readonly File[], opts: EnqueueOptions) => void;
  /** A failed file only: requests a new upload for it (the other files are untouched). */
  retry: (id: string) => void;
  /** Stops a queued or running upload and drops it from the list. */
  cancel: (id: string) => void;
  /** Drops a finished, failed or rejected item from the list. */
  dismiss: (id: string) => void;
  clearFinished: () => void;
  dismissBatchError: () => void;
  /** True while any file is queued, uploading or finishing. */
  busy: boolean;
};

export const UploadQueueContext = createContext<UploadQueue | null>(null);

export function useUploadQueue(): UploadQueue {
  const queue = useContext(UploadQueueContext);
  if (!queue) throw new Error("useUploadQueue must be used inside UploadQueueProvider.");
  return queue;
}

export const ACTIVE_STATUSES: ReadonlySet<UploadStatus> = new Set([
  "queued",
  "uploading",
  "finishing",
]);
