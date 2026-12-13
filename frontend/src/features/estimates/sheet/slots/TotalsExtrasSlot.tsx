import type { ReactNode } from "react";
import { formatMoney } from "@/lib/money";
import { formatPercent } from "@/lib/numbers";
import type { SheetTotals } from "../types";

const ZERO = "0.00";

/**
 * Extra totals rows (S2-008): allowances, tax, optional and alternates. A row shows only when
 * its value is not zero; the checks are string comparisons, never floats.
 */
export function TotalsExtrasSlot({
  totals,
  taxRatePct,
}: {
  totals: SheetTotals;
  taxRatePct: string;
}): ReactNode {
  const rows: { key: string; label: string; value: string }[] = [];
  if (totals.allowance_subtotal !== ZERO)
    rows.push({ key: "allowance", label: "Includes allowances", value: totals.allowance_subtotal });
  if (taxRatePct !== ZERO)
    rows.push({
      key: "tax",
      label: `Tax at ${formatPercent(taxRatePct)} (on ${formatMoney(totals.taxable_subtotal)})`,
      value: totals.tax,
    });
  if (totals.optional_total !== ZERO)
    rows.push({
      key: "optional",
      label: "Optional total (not included)",
      value: totals.optional_total,
    });
  if (totals.alternates_total !== ZERO)
    rows.push({ key: "alternates", label: "Alternates total", value: totals.alternates_total });
  if (rows.length === 0) return null;
  return (
    <dl className="flex flex-col gap-1.5 text-sm" data-testid="totals-extras">
      {rows.map((row) => (
        <div key={row.key} className="flex items-baseline justify-between gap-4">
          <dt className="text-muted-foreground">{row.label}</dt>
          <dd className="tabular-nums">{formatMoney(row.value)}</dd>
        </div>
      ))}
    </dl>
  );
}
