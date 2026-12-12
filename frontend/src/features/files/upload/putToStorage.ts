/**
 * The one request in the app that does not go through the generated API client (S1-011): the
 * browser PUTs the file straight to object storage at a presigned URL, so large files never pass
 * through a backend function. It is not an `/api` call, so CLAUDE.md rule 5 still holds.
 *
 * XMLHttpRequest instead of fetch because only XHR reports upload progress. Sends exactly the
 * headers the server signed (Content-Type); the browser sets Content-Length itself.
 */

export type StorageFailure = "network" | "rejected" | "aborted" | "timeout";

/**
 * A failed PUT. The message never contains the URL (it carries a signature): errors may reach
 * logs or Sentry.
 */
export class StorageUploadError extends Error {
  readonly reason: StorageFailure;
  readonly status: number;

  constructor(reason: StorageFailure, status = 0) {
    super(
      reason === "rejected"
        ? `Storage refused the upload (HTTP ${String(status)}).`
        : `The upload did not reach storage (${reason}).`,
    );
    this.name = "StorageUploadError";
    this.reason = reason;
    this.status = status;
  }
}

export type PutOptions = {
  /** Called with 0..1 as bytes leave the browser. */
  onProgress?: (fraction: number) => void;
  signal?: AbortSignal;
  /** No progress for this long fails the upload; 0 turns it off. */
  stallTimeoutMs?: number;
};

const DEFAULT_STALL_MS = 60_000;

/** Headers the browser forbids scripts to set; they are never sent even if signed. */
const FORBIDDEN = new Set(["content-length", "host", "connection"]);

export function putToStorage(
  url: string,
  headers: Readonly<Record<string, string>>,
  body: Blob,
  options: PutOptions = {},
): Promise<void> {
  const { onProgress, signal, stallTimeoutMs = DEFAULT_STALL_MS } = options;
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(new StorageUploadError("aborted"));
      return;
    }
    const xhr = new XMLHttpRequest();
    let settled = false;
    let stallTimer: ReturnType<typeof setTimeout> | undefined;

    const finish = (error?: StorageUploadError) => {
      if (settled) return;
      settled = true;
      if (stallTimer !== undefined) clearTimeout(stallTimer);
      signal?.removeEventListener("abort", onAbort);
      if (error) reject(error);
      else resolve();
    };
    const armStallTimer = () => {
      if (!stallTimeoutMs) return;
      if (stallTimer !== undefined) clearTimeout(stallTimer);
      stallTimer = setTimeout(() => {
        // Settle first: abort() fires the abort event synchronously.
        finish(new StorageUploadError("timeout"));
        xhr.abort();
      }, stallTimeoutMs);
    };
    const onAbort = () => {
      finish(new StorageUploadError("aborted"));
      xhr.abort();
    };

    xhr.open("PUT", url);
    for (const [name, value] of Object.entries(headers)) {
      if (!FORBIDDEN.has(name.toLowerCase())) xhr.setRequestHeader(name, value);
    }
    xhr.upload.onprogress = (event) => {
      armStallTimer();
      if (event.lengthComputable && event.total > 0) onProgress?.(event.loaded / event.total);
    };
    xhr.onload = () => {
      // Success is decided by the status, never by the absence of an error event.
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(1);
        finish();
      } else {
        finish(new StorageUploadError("rejected", xhr.status));
      }
    };
    xhr.onerror = () => {
      finish(new StorageUploadError("network"));
    };
    xhr.ontimeout = () => {
      finish(new StorageUploadError("timeout"));
    };
    xhr.onabort = () => {
      finish(new StorageUploadError("aborted"));
    };
    signal?.addEventListener("abort", onAbort);
    armStallTimer();
    xhr.send(body);
  });
}
