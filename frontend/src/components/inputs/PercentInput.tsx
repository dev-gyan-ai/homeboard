import { NUMBER_MESSAGES, percentInputError } from "@/lib/numbers";
import { DecimalInput, type DecimalInputProps } from "./DecimalInput";

type Props = Omit<DecimalInputProps, "scale" | "maxIntegerDigits" | "validate" | "suffix">;

/** Percent: 0 to 999.99 with up to 2 decimals (the server's `PercentInput`). */
export function PercentInput(props: Props) {
  return (
    <DecimalInput
      {...props}
      scale={2}
      maxIntegerDigits={3}
      suffix="%"
      validate={(value) => {
        const code = percentInputError(value);
        return code ? NUMBER_MESSAGES[code] : null;
      }}
    />
  );
}
