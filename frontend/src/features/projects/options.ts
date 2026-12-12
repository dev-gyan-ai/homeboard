import type { components } from "@/api/schema";

export type Project = components["schemas"]["ProjectOut"];
export type ProjectStatus = components["schemas"]["ProjectStatus"];
export type ContractType = components["schemas"]["ContractType"];
export type ProjectAddress = components["schemas"]["Address"];

/** Every project status, in workflow order (M3). */
export const PROJECT_STATUSES = [
  "pre_construction",
  "in_progress",
  "warranty",
  "closed",
] as const satisfies readonly ProjectStatus[];

export const STATUS_LABELS: Record<ProjectStatus, string> = {
  pre_construction: "Pre-construction",
  in_progress: "In progress",
  warranty: "Warranty",
  closed: "Closed",
};

/** The list's default filter (AC5): everything except Closed. */
export const DEFAULT_STATUSES: readonly ProjectStatus[] = PROJECT_STATUSES.filter(
  (status) => status !== "closed",
);

export const CONTRACT_TYPES = [
  "fixed_price",
  "cost_plus",
] as const satisfies readonly ContractType[];

export const CONTRACT_TYPE_LABELS: Record<ContractType, string> = {
  fixed_price: "Fixed price",
  cost_plus: "Cost-plus",
};

/**
 * The contract value when the API sent it (AC9): the key is absent for roles without
 * `financials.view`, so check the key, never the value. `null` means "not set".
 */
export function contractValueOf(project: Project):
  | { visible: false }
  | {
      visible: true;
      value: string | null;
    } {
  if (!("contract_value" in project) || project.contract_value === undefined) {
    return { visible: false };
  }
  return { visible: true, value: project.contract_value };
}
