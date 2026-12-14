import type { AppliedPack, PackApplyResult, StarterPack } from "./queries";

export const PACKS = "/api/v1/starter-packs";
export const APPLIED = `${PACKS}/applied`;
export const APPLY_REMODELER = `${PACKS}/remodeler/apply`;

export const REMODELER: StarterPack = {
  id: "remodeler",
  version: 1,
  name: "Remodeler",
  description: "Cost codes and templates for kitchens, baths and additions.",
  counts: { cost_codes: 70, items: 40, templates: 1 },
};
export const HOME_BUILDER: StarterPack = {
  id: "home_builder",
  version: 1,
  name: "Home builder",
  description: "New-home construction.",
  counts: { cost_codes: 90, items: 50, templates: 1 },
};
export const SPECIALTY: StarterPack = {
  id: "specialty",
  version: 1,
  name: "Specialty trade",
  description: "Single-trade contractors.",
  counts: { cost_codes: 30, items: 20, templates: 1 },
};
export const ALL_PACKS = [HOME_BUILDER, REMODELER, SPECIALTY];

export function makeApplied(over: Partial<AppliedPack> = {}): AppliedPack {
  return {
    id: "a-1",
    pack_id: "remodeler",
    pack_version: 1,
    applied_by: { id: "u-1", display_name: "Olivia Owner" },
    applied_at: "2027-03-01T15:30:00Z",
    counts: {
      cost_codes: { added: 70, skipped: 0 },
      items: { added: 40, skipped: 0 },
      templates: { added: 1, skipped: 0 },
    },
    ...over,
  };
}

export const RESULT: PackApplyResult = {
  applied_pack_id: "a-2",
  pack_id: "remodeler",
  pack_version: 1,
  cost_codes: { added: 65, skipped: 5 },
  items: { added: 38, skipped: 2 },
  templates: { added: 0, skipped: 1 },
  skipped: [
    { kind: "cost_code", key: "03-100", reason: "exists" },
    { kind: "cost_code", key: "03-200", reason: "archived" },
    { kind: "catalog_item", key: "lumber-2x4", reason: "cost_code_unavailable" },
    { kind: "catalog_item", key: "item:drywall-sheet", reason: "name_taken" },
    { kind: "estimate_template", key: "kitchen", reason: "name_taken" },
    { kind: "estimate_template", key: "bath", reason: "line_cost_code_unavailable" },
  ],
};
