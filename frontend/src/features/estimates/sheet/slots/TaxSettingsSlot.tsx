import type { ReactNode } from "react";

/** Tax settings slot in the totals panel (S2-001 stub, filled by S2-008). `onChange` saves a new tax rate string. */
export const TaxSettingsSlot: (props: {
  taxRatePct: string;
  editable: boolean;
  onChange: (value: string) => void;
}) => ReactNode = () => null;
