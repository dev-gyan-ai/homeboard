import { ESTIMATE_ID, makeEstimate } from "../header/testData";
import type { Estimate } from "../header/queries";
import type { EstimateSheet, SheetGroup, SheetLine, SheetTotals } from "./types";

export const SHEET = `/api/v1/estimates/${ESTIMATE_ID}/sheet`;
export const GROUP_ID = "0198f0a0-0000-7000-8000-00000000a601";
export const GROUP_2_ID = "0198f0a0-0000-7000-8000-00000000a602";
export const LINE_1_ID = "0198f0a0-0000-7000-8000-00000000b601";
export const LINE_2_ID = "0198f0a0-0000-7000-8000-00000000b602";
export const CODE_ID = "0198f0a0-0000-7000-8000-00000000c001";

export function makeLine(overrides: Partial<SheetLine> = {}): SheetLine {
  return {
    id: LINE_1_ID,
    group_id: GROUP_ID,
    position: 0,
    description: "Remove drywall",
    cost_code: { id: CODE_ID, code: "03", name: "Concrete", parent_id: null, archived: false },
    quantity: "2.500",
    unit: "sf",
    unit_cost: "19.99",
    markup_pct: "15.00",
    markup_pct_applied: "15.00",
    is_custom_markup: true,
    line_type: "standard",
    is_included: false,
    is_taxable: true,
    alternate_to: null,
    cost_type: null,
    catalog_item_id: null,
    cost: "49.98",
    markup: "7.50",
    price: "57.48",
    counted: true,
    ...overrides,
  };
}

export function makeGroup(overrides: Partial<SheetGroup> = {}): SheetGroup {
  return {
    id: GROUP_ID,
    name: "Demolition",
    position: 0,
    cost_code_id: null,
    totals: { cost: "149.98", markup: "17.50", price: "167.48" },
    ...overrides,
  };
}

export const WORKED_TOTALS: SheetTotals = {
  cost_total: "149.98",
  markup_total: "17.50",
  markup_pct: "11.67",
  margin_pct: "10.45",
  price_subtotal: "167.48",
  allowance_subtotal: "0.00",
  optional_total: "0.00",
  alternates_total: "0.00",
  taxable_subtotal: "167.48",
  tax: "0.00",
  grand_total: "167.48",
};

/** The ticket's worked example (AC5): two lines under a 10% global markup. */
export function makeSheet(
  overrides: Partial<EstimateSheet> = {},
  estimate: Partial<Estimate> = {},
): EstimateSheet {
  return {
    estimate: makeEstimate({ line_count: 2, ...estimate }),
    groups: [makeGroup()],
    lines: [
      makeLine(),
      makeLine({
        id: LINE_2_ID,
        position: 1,
        description: "Haul away",
        quantity: "1.000",
        unit: "ea",
        unit_cost: "100.00",
        markup_pct: null,
        markup_pct_applied: "10.00",
        is_custom_markup: false,
        cost: "100.00",
        markup: "10.00",
        price: "110.00",
      }),
    ],
    totals: WORKED_TOTALS,
    ...overrides,
  };
}
