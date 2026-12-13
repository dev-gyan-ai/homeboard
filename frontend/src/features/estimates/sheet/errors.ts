import { ApiError, errorDetails } from "@/api/errors";
import { MONEY_MESSAGES } from "@/lib/money";
import { NUMBER_MESSAGES } from "@/lib/numbers";
import { STALE_MESSAGE } from "../header/queries";

const KNOWN: Record<string, string> = {
  ...MONEY_MESSAGES,
  ...NUMBER_MESSAGES,
};

/** Plain wording for a failed sheet change; never the server's own text. */
export function sheetErrorMessage(
  err: unknown,
  fallback = "We couldn't save that change. Please try again.",
): string {
  if (err instanceof ApiError) {
    switch (err.code) {
      case "estimate_stale":
        return STALE_MESSAGE;
      case "estimate_locked":
        return "This estimate is no longer a draft, so it can't be changed.";
      case "too_many_lines":
        return "An estimate can have at most 1,000 lines.";
      case "too_many_groups":
        return "An estimate can have at most 100 groups.";
      case "total_too_large":
        return "That change would make the estimate total too large.";
      case "cost_code_archived":
        return "That cost code is archived. Choose an active one.";
      case "invalid_group_order":
        return "The groups changed. Reload the estimate and try again.";
      case "invalid_selection":
        return "That selection isn't valid. Reload the estimate and try again.";
      default:
        break;
    }
    if (err.status === 403) return "You don't have permission to change estimates.";
    if (err.status === 404) return "This estimate, group or line is no longer available.";
  }
  return fallback;
}

/** Field messages from a 422, keyed by the API field name (`unit_cost`, `markup_pct`, ...). */
export function sheetFieldErrors(err: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!(err instanceof ApiError) || err.status !== 422) return out;
  for (const detail of errorDetails(err)) {
    const name = detail.field?.replace(/^body\./, "");
    if (!name) continue;
    out[name] = (detail.code ? KNOWN[detail.code] : undefined) ?? "Check this value.";
  }
  return out;
}
