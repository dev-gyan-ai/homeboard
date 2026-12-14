import { ApiError, errorDetails } from "@/api/errors";
import { sheetErrorMessage } from "../sheet/errors";

/** Plain wording for a failed add from the catalog (never the server's text). */
export function catalogAddErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 404 && errorDetails(err).some((d) => d.field?.includes("catalog_item_id"))) {
      return "One of the selected items is no longer in the catalog. Close this and pick again.";
    }
    if (err.status === 422 && err.code !== "cost_code_archived") {
      return "Check the quantities and the group name, then try again.";
    }
  }
  return sheetErrorMessage(err, "We couldn't add those items. Please try again.");
}
