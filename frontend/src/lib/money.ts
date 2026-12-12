import { z } from "zod";

/**
 * Money helpers shared by every Sprint 1 screen (S1-001). Amounts arrive from the API as decimal
 * strings ("1234.50") and are formatted by string manipulation only: never parsed into a float.
 */

const AMOUNT_RE = /^(-?)([0-9]+)(?:\.([0-9]{1,2}))?$/;

/**
 * "1234.5" -> "$1,234.50", "-5.00" -> "-$5.00", "0" -> "$0.00". A value that isn't a plain
 * decimal with at most 2 places is returned unchanged, so nothing is silently rounded or hidden.
 */
export function formatMoney(value: string): string {
  const match = AMOUNT_RE.exec(value.trim());
  if (!match) return value;
  const [, sign = "", rawWhole = "0", rawCents = ""] = match;
  const whole = rawWhole.replace(/^0+(?=\d)/, "");
  const cents = rawCents.padEnd(2, "0");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const isZero = /^0+$/.test(whole) && /^0+$/.test(cents);
  return `${sign && !isZero ? "-" : ""}$${grouped}.${cents}`;
}

/** The backend's `MoneyInput` messages (`core/money.py`), by error code. */
export const MONEY_MESSAGES = {
  money_invalid: "Enter an amount like 1250.00",
  money_negative: "Amount can't be negative",
  money_too_precise: "Use at most 2 decimal places",
} as const;

export type MoneyErrorCode = keyof typeof MONEY_MESSAGES;

/** Plain wording for a server money error; never the raw validator text. */
export function moneyMessage(code: string | undefined): string {
  if (code && Object.hasOwn(MONEY_MESSAGES, code)) {
    return MONEY_MESSAGES[code as MoneyErrorCode];
  }
  return MONEY_MESSAGES.money_invalid;
}

const STRICT_RE = /^[0-9]{1,12}(\.[0-9]{1,2})?$/;
const NEGATIVE_RE = /^-[0-9]{1,12}(\.[0-9]+)?$/;
const TOO_PRECISE_RE = /^[0-9]{1,12}\.[0-9]{3,}$/;

/** Which `MoneyInput` rule a string breaks, or null if the server will accept it. */
export function moneyInputError(value: string): MoneyErrorCode | null {
  if (STRICT_RE.test(value)) return null;
  if (NEGATIVE_RE.test(value)) return "money_negative";
  if (TOO_PRECISE_RE.test(value)) return "money_too_precise";
  return "money_invalid";
}

/**
 * Zod mirror of the backend's strict `MoneyInput`: a non-negative amount with up to 12 digits
 * and 2 decimals ("1250", "1250.5", "1250.50"). Surrounding spaces are trimmed; nothing is
 * rounded. The output stays a string, ready to send as-is.
 */
export const moneyInputSchema = z
  .string()
  .trim()
  .superRefine((value, ctx) => {
    const code = moneyInputError(value);
    if (code) ctx.addIssue({ code: "custom", message: MONEY_MESSAGES[code] });
  });
