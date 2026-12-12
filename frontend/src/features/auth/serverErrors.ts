import type { FieldValues, Path, UseFormReturn } from "react-hook-form";
import { ApiError, errorDetails } from "@/api/errors";

/**
 * Maps `details[].field` ("body.password") onto form fields.
 * `fieldMap` translates API names to form names where they differ (new_password -> newPassword).
 * Returns true when at least one field error was applied.
 */
export function applyServerErrors<T extends FieldValues>(
  form: UseFormReturn<T>,
  err: unknown,
  fieldMap: Partial<Record<string, Path<T>>> = {},
): boolean {
  if (!(err instanceof ApiError)) return false;
  let applied = false;
  const known = Object.keys(form.getValues());
  for (const detail of errorDetails(err)) {
    const apiName = detail.field?.replace(/^body\./, "");
    if (!apiName) continue;
    const name = fieldMap[apiName] ?? (known.includes(apiName) ? (apiName as Path<T>) : undefined);
    if (!name) continue;
    // The backend's email-validator text is technical; password codes already read well.
    const message = apiName === "email" ? "Enter a valid email address." : detail.message;
    form.setError(name, { type: "server", message });
    applied = true;
  }
  return applied;
}

/** Friendly form-level text for errors that are not field errors. */
export function formErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 429) {
    const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
    return `Too many attempts. Try again in ${String(minutes)} ${minutes === 1 ? "minute" : "minutes"}.`;
  }
  return "Something went wrong. Please try again.";
}
