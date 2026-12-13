import { MONEY_MESSAGES, moneyInputError } from "@/lib/money";
import { DecimalInput, type DecimalInputProps } from "./DecimalInput";

type Props = Omit<DecimalInputProps, "scale" | "maxIntegerDigits" | "validate" | "suffix">;

/** Money: up to 12 digits and 2 decimals, never negative (the server's `MoneyInput`). */
export function MoneyInput(props: Props) {
  return (
    <DecimalInput
      {...props}
      scale={2}
      maxIntegerDigits={12}
      validate={(value) => {
        const code = moneyInputError(value);
        return code ? MONEY_MESSAGES[code] : null;
      }}
    />
  );
}
