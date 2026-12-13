import { NUMBER_MESSAGES, quantityInputError } from "@/lib/numbers";
import { DecimalInput, type DecimalInputProps } from "./DecimalInput";

type Props = Omit<DecimalInputProps, "scale" | "maxIntegerDigits" | "validate" | "suffix">;

/** Quantity: up to 9 digits and 3 decimals, never negative (the server's `QuantityInput`). */
export function QuantityInput(props: Props) {
  return (
    <DecimalInput
      {...props}
      scale={3}
      maxIntegerDigits={9}
      validate={(value) => {
        const code = quantityInputError(value);
        return code ? NUMBER_MESSAGES[code] : null;
      }}
    />
  );
}
