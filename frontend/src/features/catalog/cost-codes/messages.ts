import { ApiError } from "@/api/errors";

export const CODE_TAKEN_MESSAGE =
  "That code is already used (it may be archived). Choose another, or rename or restore the archived one.";
export const INVALID_PARENT_MESSAGE =
  "A cost code can't be moved under itself or one of its sub-codes.";
export const TOO_DEEP_MESSAGE = "Cost codes can be at most 5 levels deep.";
export const PARENT_ARCHIVED_MESSAGE = "That parent is archived. Restore it first or pick another.";
const PARENT_GONE_MESSAGE = "That parent no longer exists. Pick another.";

/** Plain wording for a failed save: which field it belongs to and what to tell the user. */
export function costCodeSaveError(err: unknown): {
  field: "code" | "parentId" | null;
  message: string;
} {
  if (err instanceof ApiError) {
    if (err.code === "code_taken") return { field: "code", message: CODE_TAKEN_MESSAGE };
    if (err.code === "invalid_parent")
      return { field: "parentId", message: INVALID_PARENT_MESSAGE };
    if (err.code === "too_deep") return { field: "parentId", message: TOO_DEEP_MESSAGE };
    if (err.code === "parent_archived") {
      return { field: "parentId", message: PARENT_ARCHIVED_MESSAGE };
    }
    if (err.status === 404) return { field: "parentId", message: PARENT_GONE_MESSAGE };
    if (err.status === 403) {
      return { field: null, message: "You don't have permission to change cost codes." };
    }
  }
  return { field: null, message: "We couldn't save this cost code. Please try again." };
}
