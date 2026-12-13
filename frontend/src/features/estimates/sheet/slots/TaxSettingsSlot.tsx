import { useState, type ReactNode } from "react";
import { PercentInput } from "@/components/inputs/PercentInput";
import { formatPercent, percentInputError } from "@/lib/numbers";

type Props = {
  taxRatePct: string;
  editable: boolean;
  onChange: (value: string) => void;
};

/** Tax rate field in the totals panel (S2-008). Saves on blur or Enter when valid and changed. */
export function TaxSettingsSlot({ taxRatePct, editable, onChange }: Props): ReactNode {
  const [draft, setDraft] = useState<string | undefined>(undefined);
  if (!editable) {
    return (
      <p className="flex items-baseline justify-between gap-4 text-sm">
        <span className="text-muted-foreground">Tax rate</span>
        <span className="tabular-nums">{formatPercent(taxRatePct)}</span>
      </p>
    );
  }
  const commit = () => {
    if (draft === undefined) return;
    const text = draft.trim();
    if (text === "" || percentInputError(text) !== null) return;
    setDraft(undefined);
    if (text !== taxRatePct) onChange(text);
  };
  return (
    <div
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          commit();
        }
      }}
    >
      <PercentInput
        id="estimate-tax-rate"
        label="Tax rate"
        value={draft ?? taxRatePct}
        onChange={setDraft}
      />
    </div>
  );
}
