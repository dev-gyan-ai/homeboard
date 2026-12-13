import { z } from "zod";
import { MAX_FOLDER_NAME } from "./folderTree";
import type { Audience, ShareImpact } from "./api";

// The server's wording (files/service_folders.py `_clean_folder_name`).
export const FOLDER_NAME_MISSING = "A folder needs a name.";
export const FOLDER_NAME_TOO_LONG = `The name is longer than ${String(MAX_FOLDER_NAME)} characters.`;

export const folderNameSchema = z.object({
  name: z.string().trim().min(1, FOLDER_NAME_MISSING).max(MAX_FOLDER_NAME, FOLDER_NAME_TOO_LONG),
});

export const AUDIENCE_LABEL: Record<Audience, string> = { client: "client", sub: "subs" };

/** What turning sharing on will make visible, in plain words (AC7). */
export function impactMessage(impact: ShareImpact): string {
  if (impact.file_count === 0) return "There are no files inside yet.";
  return `${String(impact.shared_file_count)} of ${String(impact.file_count)} files inside are marked shared. They are visible once every folder above them is shared too.`;
}
