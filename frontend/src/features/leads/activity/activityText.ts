import { ApiError, errorDetails } from "@/api/errors";
import { CONTROL_CHARS_MESSAGE, hasControlChars } from "../schemas";
import type { ActivityKind } from "./queries";

export const ACTIVITY_BODY_MAX = 2000;
export const EMPTY_BODY_MESSAGE = "Write something first.";
export const BODY_TOO_LONG_MESSAGE = `Use at most ${String(ACTIVITY_BODY_MAX)} characters.`;
export const BAD_TIME_MESSAGE = "Pick a real date and time.";

export const KIND_LABELS: Record<ActivityKind, string> = {
  note: "Note",
  call: "Call",
  email: "Email",
};

/** Bidi embedding/override and isolate controls (the server rejects them too). */
const BIDI_RE = /[‪-‮⁦-⁩]/;

/** Client-side check of an activity body; null when it is fine. */
export function bodyProblem(body: string): string | null {
  const trimmed = body.trim();
  if (trimmed === "") return EMPTY_BODY_MESSAGE;
  if (trimmed.length > ACTIVITY_BODY_MAX) return BODY_TOO_LONG_MESSAGE;
  if (hasControlChars(trimmed, true) || BIDI_RE.test(trimmed)) return CONTROL_CHARS_MESSAGE;
  return null;
}

/** Plain wording for a failed activity save or removal. */
export function activityErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 422) {
      const details = errorDetails(err);
      if (details.some((d) => d.field === "body.occurred_at")) return BAD_TIME_MESSAGE;
      const onBody = details.find((d) => d.field === "body.body");
      if (onBody?.code === "text_invalid") return CONTROL_CHARS_MESSAGE;
      if (onBody?.code === "body_too_long") return BODY_TOO_LONG_MESSAGE;
      if (onBody) return EMPTY_BODY_MESSAGE;
    }
    if (err.status === 403) return "Only the author or an Owner can change this entry.";
    if (err.status === 404) return "This entry or lead is no longer available.";
  }
  return "We couldn't save this. Please try again.";
}
