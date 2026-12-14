import { MONEY_MESSAGES, moneyInputError } from "@/lib/money";
import { NUMBER_MESSAGES, percentInputError, quantityInputError } from "@/lib/numbers";

export const DESCRIPTION_MAX = 300;
export const UNIT_MAX = 20;

export function descriptionError(value: string): string | null {
  const text = value.trim();
  if (text === "") return "Enter a description";
  return text.length > DESCRIPTION_MAX ? `Use at most ${String(DESCRIPTION_MAX)} characters` : null;
}

export function unitError(value: string): string | null {
  const text = value.trim();
  if (text === "") return "Enter a unit";
  return text.length > UNIT_MAX ? `Use at most ${String(UNIT_MAX)} characters` : null;
}

export function quantityError(value: string): string | null {
  const code = quantityInputError(value.trim());
  return code ? NUMBER_MESSAGES[code] : null;
}

export function unitCostError(value: string): string | null {
  const code = moneyInputError(value.trim());
  return code ? MONEY_MESSAGES[code] : null;
}

/** Empty is allowed: the line then uses the global markup. */
export function markupError(value: string): string | null {
  if (value.trim() === "") return null;
  const code = percentInputError(value.trim());
  return code ? NUMBER_MESSAGES[code] : null;
}
