import { makeGroup, makeLine, WORKED_TOTALS } from "../sheet/testData";
import type { Template, TemplateSheet } from "./types";

export const TEMPLATE_ID = "0198f0a0-0000-7000-8000-00000000e701";
export const TEMPLATE_2_ID = "0198f0a0-0000-7000-8000-00000000e702";
export const TEMPLATES = "/api/v1/estimate-templates";
export const TEMPLATE = `${TEMPLATES}/${TEMPLATE_ID}`;

export function makeTemplate(overrides: Partial<Template> = {}): Template {
  return {
    id: TEMPLATE_ID,
    name: "Kitchen remodel",
    description: "Mid-range kitchen",
    global_markup_pct: "10.00",
    tax_rate_pct: "0.00",
    line_count: 2,
    grand_total: "167.48",
    lock_version: 5,
    editable: true,
    archived: false,
    created_at: "2026-12-12T15:00:00Z",
    updated_at: "2026-12-12T15:00:00Z",
    ...overrides,
  };
}

export function makeTemplateSheet(
  overrides: Partial<TemplateSheet> = {},
  template: Partial<Template> = {},
): TemplateSheet {
  return {
    template: makeTemplate(template),
    groups: [makeGroup()],
    lines: [makeLine()],
    totals: WORKED_TOTALS,
    ...overrides,
  };
}

export function templatePage(items: Template[]) {
  return { items, next_cursor: null };
}
