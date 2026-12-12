import { formatBytes, formatDateTime } from "@/lib/format";
import type { FileOut } from "./types";

/** The facts shown for a file (AC4): size, uploader and upload time in the org's zone. */
export function fileMeta(file: FileOut, timeZone: string | undefined) {
  return {
    size: formatBytes(file.size_bytes),
    uploader: file.uploaded_by.name,
    uploaded: formatDateTime(file.uploaded_at, timeZone),
    type: file.extension.toUpperCase(),
  };
}

/** True when a click landed on a control inside a row (or in a portal opened from it). */
export function clickedControl(event: { target: EventTarget; currentTarget: Element }): boolean {
  const target = event.target;
  if (!(target instanceof Element) || !event.currentTarget.contains(target)) return true;
  return target.closest("button, a, input, select, textarea, [role='menuitem']") !== null;
}
