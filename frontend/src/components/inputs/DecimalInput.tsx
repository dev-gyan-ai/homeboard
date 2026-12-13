import { useId, useState } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

export type DecimalInputProps = {
  /** The value as typed: always a string, never a JavaScript number. */
  value: string;
  onChange: (value: string) => void;
  /** Most digits after the point. */
  scale: number;
  /** Most digits before the point. */
  maxIntegerDigits: number;
  label: string;
  /** A message from the form or the server; wins over `validate`. */
  error?: string | undefined;
  /** Checks the value once the user leaves the field; returns a message or null. */
  validate?: ((value: string) => string | null) | undefined;
  /** Text shown after the number, such as "%". */
  suffix?: string;
  id?: string;
  disabled?: boolean;
  className?: string;
};

/**
 * A text field for a decimal kept as a string (S2-001 AC9): numeric keypad on a phone, 44 px
 * tall, and text that would break the shape (a minus sign, a 3rd money decimal) is refused as
 * it is typed or pasted. Money, percent and quantity inputs wrap it.
 */
export function DecimalInput({
  value,
  onChange,
  scale,
  maxIntegerDigits,
  label,
  error,
  validate,
  suffix,
  id,
  disabled,
  className,
}: DecimalInputProps) {
  const generated = useId();
  const inputId = id ?? generated;
  const errorId = `${inputId}-error`;
  const [touched, setTouched] = useState(false);
  const allowed = new RegExp(`^[0-9]{0,${maxIntegerDigits}}(\\.[0-9]{0,${scale}})?$`);
  const message = error ?? (touched && value !== "" ? (validate?.(value) ?? null) : null);
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <Label htmlFor={inputId}>{label}</Label>
      <div className="flex items-center gap-2">
        <Input
          id={inputId}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          value={value}
          disabled={disabled}
          aria-invalid={message ? true : undefined}
          aria-describedby={message ? errorId : undefined}
          onChange={(event) => {
            if (allowed.test(event.target.value)) onChange(event.target.value);
          }}
          onBlur={() => {
            setTouched(true);
          }}
        />
        {suffix ? (
          <span aria-hidden="true" className="text-sm text-muted-foreground">
            {suffix}
          </span>
        ) : null}
      </div>
      {message ? (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {message}
        </p>
      ) : null}
    </div>
  );
}
