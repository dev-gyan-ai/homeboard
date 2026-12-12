import { ApiError } from "@/api/errors";

/** User-facing text for the backend's single-use token failures. */
export function tokenErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "token_used") return "This link was already used.";
    if (err.code === "token_expired") return "This link has expired.";
    if (err.code === "token_invalid") return "This link isn't valid.";
  }
  return "Something went wrong. Please try again.";
}
