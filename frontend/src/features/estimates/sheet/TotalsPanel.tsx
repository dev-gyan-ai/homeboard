import { useId, useState } from "react";
import { ChevronUpIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatMoney } from "@/lib/money";
import { formatPercent } from "@/lib/numbers";
import { cn } from "@/lib/utils";
import { TaxSettingsSlot } from "./slots/TaxSettingsSlot";
import { TotalsExtrasSlot } from "./slots/TotalsExtrasSlot";
import type { SheetTotals } from "./types";

export type TotalsPanelProps = {
  totals: SheetTotals;
  globalMarkupPct: string;
  taxRatePct: string;
  editable: boolean;
  /** True while a change is being saved: the old numbers stay with an "Updating…" label. */
  updating?: boolean;
  onTaxRate: (value: string) => void;
};

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-4", strong && "font-semibold")}>
      <dt className={strong ? "" : "text-muted-foreground"}>{label}</dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}

/**
 * Cost, markup, margin and the totals of an estimate (S2-006 AC4). Every value is the server's
 * string, only formatted here. From `md` it is a side panel; on a phone it is a sticky bar that
 * shows the grand total and expands to the full panel.
 */
export function TotalsPanel({
  totals,
  globalMarkupPct,
  taxRatePct,
  editable,
  updating = false,
  onTaxRate,
}: TotalsPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const bodyId = useId();
  return (
    <aside
      aria-label="Estimate totals"
      data-testid="totals-panel"
      className="sticky bottom-0 z-10 min-w-0 border-t bg-background py-2 md:static md:rounded-lg md:border md:p-4"
    >
      <Button
        type="button"
        variant="ghost"
        className="flex min-h-11 w-full items-center justify-between gap-2 md:hidden"
        aria-expanded={expanded}
        aria-controls={bodyId}
        onClick={() => {
          setExpanded((value) => !value);
        }}
      >
        <span>Total</span>
        <span className="flex items-center gap-2 font-semibold tabular-nums">
          <span data-testid="totals-bar-total">{formatMoney(totals.grand_total)}</span>
          <ChevronUpIcon
            aria-hidden="true"
            className={cn("size-4 transition-transform", expanded && "rotate-180")}
          />
        </span>
      </Button>
      <div id={bodyId} className={cn("flex-col gap-3", expanded ? "flex" : "hidden", "md:flex")}>
        <p role="status" className="min-h-5 text-sm text-muted-foreground">
          {updating ? "Updating…" : ""}
        </p>
        <dl className="flex flex-col gap-1.5 text-sm" data-testid="totals-rows">
          <Row label="Cost total" value={formatMoney(totals.cost_total)} />
          <Row label="Markup total" value={formatMoney(totals.markup_total)} />
          <Row label="Markup % on cost" value={formatPercent(totals.markup_pct)} />
          <Row label="Margin %" value={formatPercent(totals.margin_pct)} />
          <Row label="Global markup" value={formatPercent(globalMarkupPct)} />
          <Row label="Price subtotal" value={formatMoney(totals.price_subtotal)} />
        </dl>
        <TotalsExtrasSlot totals={totals} taxRatePct={taxRatePct} />
        <TaxSettingsSlot taxRatePct={taxRatePct} editable={editable} onChange={onTaxRate} />
        <dl className="border-t pt-2 text-base">
          <Row label="Grand total" value={formatMoney(totals.grand_total)} strong />
        </dl>
      </div>
    </aside>
  );
}
