import type { components } from "@/api/schema";

export type EstimateSheet = components["schemas"]["EstimateSheetOut"];
export type SheetLine = components["schemas"]["SheetLineOut"];
export type SheetGroup = components["schemas"]["SheetGroupOut"];
export type SheetTotals = components["schemas"]["EstimateTotalsOut"];
/** A partial line edit. `markup_pct: null` clears the line's own markup (it inherits the global one). */
export type LinePatch = Omit<components["schemas"]["LineUpdate"], "base_version">;

/** What the editor draws. Every amount is the server's string; nothing here is computed. */
export type SheetView = {
  groups: SheetGroup[];
  lines: SheetLine[];
  totals: SheetTotals;
  globalMarkupPct: string;
  taxRatePct: string;
  lockVersion: number;
};

export function toSheetView(sheet: EstimateSheet): SheetView {
  return {
    groups: sheet.groups,
    lines: sheet.lines,
    totals: sheet.totals,
    globalMarkupPct: sheet.estimate.global_markup_pct,
    taxRatePct: sheet.estimate.tax_rate_pct,
    lockVersion: sheet.estimate.lock_version,
  };
}

/** A new line as typed: quantity, money and percent stay strings. */
export type LineDraft = {
  /** Omit to add to the "General" group (created when missing). */
  groupId?: string | undefined;
  description: string;
  costCodeId: string;
  quantity: string;
  unit: string;
  unitCost: string;
  /** Omit to inherit the global markup. */
  markupPct?: string | undefined;
};
