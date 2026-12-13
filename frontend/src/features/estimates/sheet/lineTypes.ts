import type { components } from "@/api/schema";

export type LineType = components["schemas"]["LineType"];

export const LINE_TYPE_LABELS: Record<LineType, string> = {
  standard: "Standard",
  allowance: "Allowance",
  optional: "Optional",
  alternate: "Alternate",
};

export const LINE_TYPES: readonly LineType[] = ["standard", "allowance", "optional", "alternate"];
