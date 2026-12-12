import type { UploadTicket } from "../api";
import { checkFile, MAX_BATCH_FILES, uploadProblem } from "../types";
import { StorageUploadError } from "./putToStorage";
import { rejectedIndexes, rejectionMessage, uploadFailureDetail } from "./uploadErrors";
import type { EnqueueOptions, UploadItem, UploadStatus } from "./uploadQueue";

export type UploadEngineDeps = {
  /** One presigned upload per file, in order (`POST …/files/uploads`). */
  requestTickets: (
    projectId: string,
    folderId: string | undefined,
    files: readonly File[],
  ) => Promise<UploadTicket[]>;
  /** The direct PUT to storage. */
  put: (
    ticket: UploadTicket,
    file: File,
    onProgress: (fraction: number) => void,
    signal: AbortSignal,
  ) => Promise<void>;
  /** `POST /files/{id}/complete`. */
  complete: (fileId: string) => Promise<unknown>;
  onChange: (items: UploadItem[]) => void;
  /** A file of `projectId` is now listed: refresh its lists. */
  onUploaded: (projectId: string) => void;
  /** Parallel PUTs (design: 3). */
  concurrency?: number;
};

type Entry = {
  id: string;
  file: File;
  projectId: string;
  folderId: string | undefined;
  status: UploadStatus;
  progress: number;
  message?: string;
  ticket?: UploadTicket;
  controller?: AbortController;
  /** Bumped on retry and cancel, so a stale async result can never touch the entry. */
  attempt: number;
};

/**
 * The upload queue's engine (S1-011 AC1–AC3), free of React so it can be tested directly.
 * Flow per batch: check each file, one intent request for the good ones, then at most
 * `concurrency` PUTs at a time, each followed by complete. A file counts as done only after the
 * PUT returned 2xx **and** complete succeeded; any failure marks that file alone as failed.
 */
export class UploadEngine {
  private readonly deps: UploadEngineDeps;
  private readonly concurrency: number;
  private readonly entries = new Map<string, Entry>();
  private order: string[] = [];
  private seq = 0;
  private disposed = false;

  constructor(deps: UploadEngineDeps) {
    this.deps = deps;
    this.concurrency = Math.max(1, deps.concurrency ?? 3);
  }

  /** Returns a batch-level refusal (too many files), or null when the batch was accepted. */
  enqueue(files: readonly File[], opts: EnqueueOptions): string | null {
    if (this.disposed || files.length === 0) return null;
    if (files.length > MAX_BATCH_FILES) return uploadProblem.tooMany(files.length);
    const accepted: Entry[] = [];
    for (const file of files) {
      const problem = checkFile(file);
      const entry: Entry = {
        id: `upload-${String(++this.seq)}`,
        file,
        projectId: opts.projectId,
        folderId: opts.folderId,
        status: problem ? "rejected" : "queued",
        progress: 0,
        attempt: 0,
        ...(problem ? { message: problem } : {}),
      };
      this.entries.set(entry.id, entry);
      this.order.push(entry.id);
      if (!problem) accepted.push(entry);
    }
    this.publish();
    if (accepted.length > 0) void this.requestTickets(accepted);
    return null;
  }

  retry(id: string): void {
    const entry = this.entries.get(id);
    if (!entry || entry.status !== "failed" || this.disposed) return;
    entry.attempt += 1;
    entry.status = "queued";
    entry.progress = 0;
    delete entry.message;
    delete entry.ticket;
    this.publish();
    void this.requestTickets([entry]);
  }

  cancel(id: string): void {
    const entry = this.entries.get(id);
    if (!entry) return;
    entry.attempt += 1;
    entry.controller?.abort();
    this.remove(id);
    this.pump();
  }

  dismiss(id: string): void {
    const entry = this.entries.get(id);
    if (!entry || isActive(entry.status)) return;
    this.remove(id);
  }

  clearFinished(): void {
    for (const id of [...this.order]) {
      const entry = this.entries.get(id);
      if (entry && (entry.status === "done" || entry.status === "rejected")) this.remove(id);
    }
  }

  /** Re-arms the engine after `dispose` (React StrictMode re-runs effects in development). */
  resume(): void {
    this.disposed = false;
  }

  /** Stops every running upload; nothing is published afterwards. */
  dispose(): void {
    this.disposed = true;
    for (const entry of this.entries.values()) {
      entry.attempt += 1;
      entry.controller?.abort();
    }
  }

  snapshot(): UploadItem[] {
    return this.order.flatMap((id) => {
      const entry = this.entries.get(id);
      if (!entry) return [];
      const item: UploadItem = {
        id: entry.id,
        name: entry.file.name,
        size: entry.file.size,
        projectId: entry.projectId,
        status: entry.status,
        progress: entry.progress,
      };
      if (entry.message !== undefined) item.message = entry.message;
      return [item];
    });
  }

  private remove(id: string): void {
    this.entries.delete(id);
    this.order = this.order.filter((other) => other !== id);
    this.publish();
  }

  private current(entry: Entry, attempt: number): boolean {
    return !this.disposed && this.entries.get(entry.id) === entry && entry.attempt === attempt;
  }

  private async requestTickets(batch: readonly Entry[]): Promise<void> {
    // One request per project and folder (a retry is a batch of one).
    const first = batch[0];
    if (!first) return;
    const attempts = batch.map((entry) => entry.attempt);
    let tickets: UploadTicket[];
    try {
      tickets = await this.deps.requestTickets(
        first.projectId,
        first.folderId,
        batch.map((entry) => entry.file),
      );
    } catch (err) {
      // The server refused the batch and created nothing: name the refused files; the rest
      // were fine and can be retried one by one.
      const refused = rejectedIndexes(err);
      batch.forEach((entry, index) => {
        if (!this.current(entry, attempts[index] ?? -1)) return;
        if (refused.has(index)) {
          entry.status = "rejected";
          entry.message = rejectionMessage(refused.get(index), entry.file.name);
        } else {
          entry.status = "failed";
          entry.message =
            refused.size > 0
              ? "Another file in this batch was refused. Try again."
              : uploadFailureDetail(err);
        }
      });
      this.publish();
      return;
    }
    batch.forEach((entry, index) => {
      const ticket = tickets[index];
      if (ticket && this.current(entry, attempts[index] ?? -1)) entry.ticket = ticket;
    });
    this.pump();
  }

  private pump(): void {
    if (this.disposed) return;
    let running = 0;
    for (const entry of this.entries.values()) {
      if (entry.status === "uploading" || entry.status === "finishing") running += 1;
    }
    for (const id of this.order) {
      if (running >= this.concurrency) break;
      const entry = this.entries.get(id);
      if (entry?.status === "queued" && entry.ticket) {
        running += 1;
        void this.run(entry, entry.ticket);
      }
    }
  }

  private async run(entry: Entry, ticket: UploadTicket): Promise<void> {
    const attempt = entry.attempt;
    const controller = new AbortController();
    entry.controller = controller;
    entry.status = "uploading";
    entry.progress = 0;
    this.publish();
    try {
      await this.deps.put(
        ticket,
        entry.file,
        (fraction) => {
          if (!this.current(entry, attempt) || entry.status !== "uploading") return;
          entry.progress = Math.min(1, Math.max(0, fraction));
          this.publish();
        },
        controller.signal,
      );
      if (!this.current(entry, attempt)) return;
      entry.status = "finishing";
      entry.progress = 1;
      this.publish();
      await this.deps.complete(ticket.file_id);
      if (!this.current(entry, attempt)) return;
      entry.status = "done";
      delete entry.ticket;
      this.publish();
      this.deps.onUploaded(entry.projectId);
    } catch (err) {
      if (!this.current(entry, attempt)) return;
      if (err instanceof StorageUploadError && err.reason === "aborted") {
        this.remove(entry.id);
      } else {
        // Never "done": the PUT or the complete failed. Retry asks for a new upload.
        entry.status = "failed";
        entry.message = uploadFailureDetail(err);
        entry.progress = 0;
        delete entry.ticket;
        this.publish();
      }
    } finally {
      if (entry.controller === controller) delete entry.controller;
      this.pump();
    }
  }

  private publish(): void {
    if (!this.disposed) this.deps.onChange(this.snapshot());
  }
}

function isActive(status: UploadStatus): boolean {
  return status === "queued" || status === "uploading" || status === "finishing";
}
