import { ApiError, errorDetails } from "@/api/errors";
import { extensionOf, uploadProblem } from "../types";
import { StorageUploadError } from "./putToStorage";

/**
 * The line under "Upload failed" for a file whose upload (intent, PUT or complete) failed
 * (S1-011 AC2). Plain wording per code; never the server's or the browser's raw text.
 */
export function uploadFailureDetail(err: unknown): string {
  if (err instanceof StorageUploadError) {
    if (err.reason === "rejected") {
      return err.status === 403
        ? "The upload link expired or was refused. Try again."
        : "Storage refused the file. Try again.";
    }
    if (err.reason === "timeout") return "The upload stalled. Check your connection and try again.";
    return "The connection dropped. Check your connection and try again.";
  }
  if (err instanceof ApiError) {
    if (err.code === "upload_size_mismatch") return "The file changed while uploading. Try again.";
    if (err.code === "upload_incomplete") return "The file didn't reach storage. Try again.";
    if (err.status === 503) return "File storage is unavailable right now. Try again in a minute.";
    if (err.status === 403) return "You don't have permission to upload files here.";
    if (err.status === 404) return "This project is no longer available.";
    if (err.status === 429) return "Too many uploads at once. Wait a minute and try again.";
  }
  return "Something went wrong. Try again.";
}

/** Plain wording for one of the server's per-file 422 codes (AC3), naming the file. */
export function rejectionMessage(code: string | undefined, name: string): string {
  switch (code) {
    case "name_invalid":
      return uploadProblem.nameMissing();
    case "name_too_long":
      return uploadProblem.nameTooLong(name);
    case "file_type_not_allowed":
      return extensionOf(name) === undefined
        ? uploadProblem.noType(name)
        : uploadProblem.typeNotAllowed(name);
    case "declared_type_mismatch":
      return uploadProblem.typeMismatch(name);
    case "file_too_large":
      return uploadProblem.tooLarge(name);
    default:
      return `${name} can't be uploaded.`;
  }
}

/**
 * The server refused a batch (422): which files (by index in the request) it named, with the
 * code. Empty when the error isn't a per-file refusal.
 */
export function rejectedIndexes(err: unknown): Map<number, string | undefined> {
  const out = new Map<number, string | undefined>();
  if (!(err instanceof ApiError) || err.status !== 422) return out;
  for (const detail of errorDetails(err)) {
    const match = /^body\.files\.(\d+)(\.|$)/.exec(detail.field ?? "");
    if (!match?.[1]) continue;
    const index = Number(match[1]);
    if (!out.has(index)) out.set(index, detail.code);
  }
  return out;
}
