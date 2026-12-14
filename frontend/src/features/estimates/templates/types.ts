import type { components } from "@/api/schema";
import type { SheetView } from "../sheet/types";

export type Template = components["schemas"]["TemplateOut"];
export type TemplateSheet = components["schemas"]["TemplateSheetOut"];

/** What the shared `SheetEditor` draws for a template: the same shape as an estimate sheet. */
export function toTemplateSheetView(sheet: TemplateSheet): SheetView {
  return {
    groups: sheet.groups,
    lines: sheet.lines,
    totals: sheet.totals,
    globalMarkupPct: sheet.template.global_markup_pct,
    taxRatePct: sheet.template.tax_rate_pct,
    lockVersion: sheet.template.lock_version,
  };
}
