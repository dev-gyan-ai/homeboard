import { z } from "zod";
import { formatMoney } from "./money";

/**
 * Percent and quantity helpers (S2-001). Like `money.ts`, everything works on strings: a value is
 * never parsed into a JavaScript number, so nothing is rounded or lost.
 */

const PERCENT_RE = /^([0-9]+)(?:\.([0-9]{1,2}))?$/;
const QUANTITY_RE = /^([0-9]+)(?:\.([0-9]{1,3}))?$/;

function stripZeros(whole: string): string {
  return whole.replace(/^0+(?=\d)/, "");
}

/** "12.5" -> "12.50%". A value that isn't a plain decimal with at most 2 places is returned unchanged. */
export function formatPercent(value: string): string {
  const match = PERCENT_RE.exec(value.trim());
  if (!match) return value;
  const [, whole = "0", fraction = ""] = match;
  return `${stripZeros(whole)}.${fraction.padEnd(2, "0")}%`;
}

/** "2.500" -> "2.5", "3.000" -> "3", "0.250" -> "0.25". Other text is returned unchanged. */
export function formatQuantity(value: string): string {
  const match = QUANTITY_RE.exec(value.trim());
  if (!match) return value;
  const [, whole = "0", fraction = ""] = match;
  const trimmed = fraction.replace(/0+$/, "");
  return trimmed ? `${stripZeros(whole)}.${trimmed}` : stripZeros(whole);
}

/** "4250.00" -> "+$4,250.00", "-12.30" -> "-$12.30", "0.00" -> "$0.00". */
export function formatMoneyDelta(value: string): string {
  const formatted = formatMoney(value);
  if (!formatted.startsWith("$") || formatted === "$0.00") return formatted;
  return `+${formatted}`;
}

/** The backend's percent and quantity messages (`core/numbers.py`), verbatim. */
export const NUMBER_MESSAGES = {
  percent_invalid: "Enter a percent like 12.50",
  percent_range: "Percent must be between 0 and 999.99",
  percent_too_precise: "Use at most 2 decimal places",
  quantity_invalid: "Enter a quantity like 2.5",
  quantity_negative: "Quantity can't be negative",
  quantity_too_precise: "Use at most 3 decimal places",
  quantity_range: "Quantity must be less than 1,000,000,000",
} as const;

export type NumberErrorCode = keyof typeof NUMBER_MESSAGES;

const PERCENT_OK = /^[0-9]{1,3}(\.[0-9]{1,2})?$/;
const QUANTITY_OK = /^[0-9]{1,9}(\.[0-9]{1,3})?$/;
const UNSIGNED = /^([0-9]+)(?:\.([0-9]+))?$/;
const NEGATIVE = /^-[0-9]+(\.[0-9]+)?$/;

/** Which percent rule a string breaks, or null if the server will accept it. */
export function percentInputError(value: string): NumberErrorCode | null {
  if (PERCENT_OK.test(value)) return null;
  if (NEGATIVE.test(value)) return "percent_range";
  const match = UNSIGNED.exec(value);
  if (match) return (match[1]?.length ?? 0) > 3 ? "percent_range" : "percent_too_precise";
  return "percent_invalid";
}

/** Which quantity rule a string breaks, or null if the server will accept it. */
export function quantityInputError(value: string): NumberErrorCode | null {
  if (QUANTITY_OK.test(value)) return null;
  if (NEGATIVE.test(value)) return "quantity_negative";
  const match = UNSIGNED.exec(value);
  if (match) return (match[1]?.length ?? 0) > 9 ? "quantity_range" : "quantity_too_precise";
  return "quantity_invalid";
}

/** Zod mirror of the backend `PercentInput`: 0 to 999.99, at most 2 decimals, a string. */
export const percentInputSchema = z
  .string()
  .trim()
  .superRefine((value, ctx) => {
    const code = percentInputError(value);
    if (code) ctx.addIssue({ code: "custom", message: NUMBER_MESSAGES[code] });
  });

/** Zod mirror of the backend `QuantityInput`: not negative, at most 3 decimals, 9 whole digits. */
export const quantityInputSchema = z
  .string()
  .trim()
  .superRefine((value, ctx) => {
    const code = quantityInputError(value);
    if (code) ctx.addIssue({ code: "custom", message: NUMBER_MESSAGES[code] });
  });
