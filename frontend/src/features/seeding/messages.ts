import { ApiError } from "@/api/errors";
import type { SkippedPackRow } from "./queries";

export const APPLY_FAILED_MESSAGE = "Couldn't load the starter set. Nothing was changed.";
export const ASK_OWNER_MESSAGE = "Ask the owner to load the starter set.";

/** Plain wording for a failed load; the server's own text is never shown. */
export function applyErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 403) {
    return "Only the owner can load a starter set. Nothing was changed.";
  }
  return APPLY_FAILED_MESSAGE;
}

export const KIND_LABEL: Record<SkippedPackRow["kind"], string> = {
  cost_code: "Cost code",
  catalog_item: "Item",
  estimate_template: "Template",
};

export const REASON_LABEL: Record<SkippedPackRow["reason"], string> = {
  exists: "You already have it, so it was left as it is.",
  archived: "It is archived in your catalog, so it was not restored.",
  parent_unavailable: "Its parent cost code was not available.",
  cost_code_unavailable: "Its cost code was not available.",
  name_taken: "Another record already uses this name.",
  line_cost_code_unavailable: "The template was added, but a line has no cost code.",
};

/** Wording by kind and reason: `name_taken` means different things for items and templates. */
export function skipReasonText(row: SkippedPackRow): string {
  if (row.reason === "name_taken") {
    if (row.kind === "catalog_item") {
      return "You already have an item with this name under the same cost code.";
    }
    if (row.kind === "estimate_template") return "Another template already uses this name.";
  }
  return REASON_LABEL[row.reason];
}

/** A readable label for a pack key such as "item:drywall-sheet" or "code:06-100". */
export function skipRowLabel(row: SkippedPackRow): string {
  const tail = row.key.slice(row.key.lastIndexOf(":") + 1);
  if (row.kind === "cost_code") return tail;
  const words = tail.replace(/[-_.]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : row.key;
}
