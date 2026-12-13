import { z } from "zod";
import type { EstimateStatus } from "../header/queries";

/** Newest status order, used for the checkboxes and to keep the query key stable. */
export const LIST_STATUSES: readonly EstimateStatus[] = ["draft", "sent", "accepted", "superseded"];
export const DEFAULT_STATUSES: readonly EstimateStatus[] = ["draft", "sent", "accepted"];

export type OwnerTypeFilter = "lead" | "project";
export type EstimateSort = "updated_at" | "name" | "grand_total";

export type EstimateListFilters = {
  statuses: EstimateStatus[];
  ownerType: OwnerTypeFilter | "";
  q: string;
  sort: EstimateSort;
  order: "asc" | "desc";
};

export const DEFAULT_FILTERS: EstimateListFilters = {
  statuses: [...DEFAULT_STATUSES],
  ownerType: "",
  q: "",
  sort: "updated_at",
  order: "desc",
};

export type EstimatesSearch = {
  status?: EstimateStatus[];
  owner?: OwnerTypeFilter;
  q?: string;
  sort?: EstimateSort;
  order?: "asc" | "desc";
};

function hasControlChars(value: string): boolean {
  for (const char of value) {
    const code = char.charCodeAt(0);
    const bidi = (code >= 0x202a && code <= 0x202e) || (code >= 0x2066 && code <= 0x2069);
    if (code <= 0x1f || (code >= 0x7f && code <= 0x9f) || bidi) return true;
  }
  return false;
}

const statusSet = new Set<string>(LIST_STATUSES);

// Anything invalid in the URL is ignored instead of being sent to the API (a 422 would blank the list).
const searchSchema = z.object({
  status: z
    .unknown()
    .transform((raw): EstimateStatus[] => {
      const values = Array.isArray(raw) ? raw : [raw];
      const picked = values.filter(
        (v): v is EstimateStatus => typeof v === "string" && statusSet.has(v),
      );
      return LIST_STATUSES.filter((s) => picked.includes(s));
    })
    .catch([]),
  owner: z.enum(["lead", "project"]).optional().catch(undefined),
  q: z
    .string()
    .trim()
    .max(100)
    .refine((v) => !hasControlChars(v))
    .optional()
    .catch(undefined),
  sort: z.enum(["updated_at", "name", "grand_total"]).optional().catch(undefined),
  order: z.enum(["asc", "desc"]).optional().catch(undefined),
});

export function parseEstimatesSearch(raw: unknown): EstimateListFilters {
  const parsed = searchSchema.safeParse(raw ?? {});
  if (!parsed.success) return DEFAULT_FILTERS;
  const d = parsed.data;
  return {
    statuses: d.status.length > 0 ? d.status : [...DEFAULT_STATUSES],
    ownerType: d.owner ?? "",
    q: d.q ?? "",
    sort: d.sort ?? DEFAULT_FILTERS.sort,
    order: d.order ?? DEFAULT_FILTERS.order,
  };
}

function isDefaultStatuses(statuses: readonly EstimateStatus[]): boolean {
  return (
    statuses.length === DEFAULT_STATUSES.length &&
    DEFAULT_STATUSES.every((s) => statuses.includes(s))
  );
}

/** Filters back to URL params; defaults are left out so the URL stays short. */
export function toEstimatesSearch(filters: EstimateListFilters): EstimatesSearch {
  const search: EstimatesSearch = {};
  if (!isDefaultStatuses(filters.statuses)) search.status = filters.statuses;
  if (filters.ownerType) search.owner = filters.ownerType;
  if (filters.q) search.q = filters.q;
  if (filters.sort !== DEFAULT_FILTERS.sort) search.sort = filters.sort;
  if (filters.order !== DEFAULT_FILTERS.order) search.order = filters.order;
  return search;
}

/** True when the status set, owner type or search narrows the list (sorting doesn't). */
export function hasActiveFilters(filters: EstimateListFilters): boolean {
  return !isDefaultStatuses(filters.statuses) || filters.ownerType !== "" || filters.q !== "";
}
