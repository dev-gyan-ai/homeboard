import type { ReactNode } from "react";
import type { SheetTotals } from "../types";

/** Extra totals rows slot (S2-001 stub, filled by S2-008): allowances, optional, alternates, tax. Rendered before the grand total. */
export const TotalsExtrasSlot: (props: {
  totals: SheetTotals;
  taxRatePct: string;
}) => ReactNode = () => null;
