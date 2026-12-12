import { z } from "zod";

export const ORG_NAME_MAX = 120;

/** The backend's messages for `body.name` (S0-007 AC2), by error code. */
export const ORG_NAME_MESSAGES = {
  org_name_required: "Company name is required.",
  org_name_too_long: "Company name must be 120 characters or fewer.",
  org_name_invalid: "Company name can't contain control characters.",
} as const;

// Control characters and lone surrogates, like the backend's unicodedata Cc/Cs check.
const FORBIDDEN = /[\p{Cc}\p{Cs}]/u;

/** Length in code points, as Python counts it (an emoji is 1, not 2 UTF-16 units). */
export function codePointLength(value: string): number {
  let count = 0;
  for (const char of value) if (char) count += 1;
  return count;
}

/** Mirrors the backend: trimmed, 1..120 characters (counted as code points, like Python). */
export const createCompanySchema = z.object({
  name: z
    .string()
    .trim()
    .min(1, ORG_NAME_MESSAGES.org_name_required)
    .refine((value) => codePointLength(value) <= ORG_NAME_MAX, ORG_NAME_MESSAGES.org_name_too_long)
    .refine((value) => !FORBIDDEN.test(value), ORG_NAME_MESSAGES.org_name_invalid),
});
export type CreateCompanyValues = z.infer<typeof createCompanySchema>;

/** Plain wording for a server error on the name field; never the raw validator text. */
export function orgNameMessage(code: string | undefined): string {
  if (code && Object.hasOwn(ORG_NAME_MESSAGES, code)) {
    return ORG_NAME_MESSAGES[code as keyof typeof ORG_NAME_MESSAGES];
  }
  return "Enter a valid company name.";
}
