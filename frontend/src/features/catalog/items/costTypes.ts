import type { components } from "@/api/schema";

export type CostType = components["schemas"]["CostType"];

/** The fixed list of cost types, in display order (also used by the estimate catalog picker). */
export const COST_TYPES: readonly CostType[] = [
  "labor",
  "material",
  "subcontractor",
  "equipment",
  "other",
];

export const COST_TYPE_LABELS: Record<CostType, string> = {
  labor: "Labor",
  material: "Material",
  subcontractor: "Subcontractor",
  equipment: "Equipment",
  other: "Other",
};

export function isCostType(value: unknown): value is CostType {
  return typeof value === "string" && (COST_TYPES as readonly string[]).includes(value);
}
