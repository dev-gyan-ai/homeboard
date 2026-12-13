import { z } from "zod";
import {
  LEAD_SORTS,
  LEAD_SOURCES,
  LEAD_STATUSES,
  PROJECT_TYPES,
  type LeadSort,
  type LeadSource,
  type LeadStatus,
  type ProjectType,
} from "./options";
import { hasControlChars } from "./schemas";

/** The list filters (S1-003 AC4). Empty strings mean "any". */
export type LeadListFilters = {
  statuses: LeadStatus[];
  source: LeadSource | "";
  salespersonId: string;
  projectType: ProjectType | "";
  q: string;
  sort: LeadSort;
  order: "asc" | "desc";
  /** Only possible spam (a tripped honeypot on the public form); off = the normal pipeline. */
  possibleSpam: boolean;
};

export const DEFAULT_LEAD_FILTERS: LeadListFilters = {
  statuses: [],
  source: "",
  salespersonId: "",
  projectType: "",
  q: "",
  sort: "created_at",
  order: "desc",
  possibleSpam: false,
};

/** The `/leads` URL search params: filters plus `view=list` from the List tab. */
export type LeadsSearch = {
  status?: LeadStatus[];
  source?: LeadSource;
  salespersonId?: string;
  projectType?: ProjectType;
  q?: string;
  sort?: LeadSort;
  order?: "asc" | "desc";
  spam?: true;
  view?: "list";
};

const statusSet = new Set<string>(LEAD_STATUSES);

// Invalid values in the URL are ignored rather than sent to the API (a 422 would blank the list).
const searchSchema = z.object({
  status: z
    .unknown()
    .transform((raw): LeadStatus[] => {
      const values = Array.isArray(raw) ? raw : [raw];
      const picked = values.filter(
        (v): v is LeadStatus => typeof v === "string" && statusSet.has(v),
      );
      // Keep pipeline order and drop repeats, so the query key is stable.
      return LEAD_STATUSES.filter((s) => picked.includes(s));
    })
    .catch([]),
  source: z.enum(LEAD_SOURCES).optional().catch(undefined),
  salespersonId: z.uuid().optional().catch(undefined),
  projectType: z.enum(PROJECT_TYPES).optional().catch(undefined),
  // Control characters (C0, DEL, C1) are never typed into the search box; the API rejects them,
  // so a link carrying one is treated as no search.
  q: z
    .string()
    .trim()
    .max(100)
    .refine((v) => !hasControlChars(v))
    .optional()
    .catch(undefined),
  sort: z.enum(LEAD_SORTS).optional().catch(undefined),
  order: z.enum(["asc", "desc"]).optional().catch(undefined),
  spam: z.literal(true).optional().catch(undefined),
  view: z.literal("list").optional().catch(undefined),
});

export function parseLeadsSearch(raw: unknown): { filters: LeadListFilters; view?: "list" } {
  const parsed = searchSchema.safeParse(raw ?? {});
  if (!parsed.success) return { filters: DEFAULT_LEAD_FILTERS };
  const d = parsed.data;
  const filters: LeadListFilters = {
    statuses: d.status,
    source: d.source ?? "",
    salespersonId: d.salespersonId ?? "",
    projectType: d.projectType ?? "",
    q: d.q ?? "",
    sort: d.sort ?? DEFAULT_LEAD_FILTERS.sort,
    order: d.order ?? DEFAULT_LEAD_FILTERS.order,
    possibleSpam: d.spam === true,
  };
  return d.view ? { filters, view: d.view } : { filters };
}

/** Filters back to URL params; defaults and blanks are left out so the URL stays short. */
export function toLeadsSearch(filters: LeadListFilters): LeadsSearch {
  const search: LeadsSearch = {};
  if (filters.statuses.length > 0) search.status = filters.statuses;
  if (filters.source) search.source = filters.source;
  if (filters.salespersonId) search.salespersonId = filters.salespersonId;
  if (filters.projectType) search.projectType = filters.projectType;
  if (filters.q) search.q = filters.q;
  if (filters.sort !== DEFAULT_LEAD_FILTERS.sort) search.sort = filters.sort;
  if (filters.order !== DEFAULT_LEAD_FILTERS.order) search.order = filters.order;
  if (filters.possibleSpam) search.spam = true;
  return search;
}

/** True when any filter or search narrows the list (sorting doesn't). */
export function hasActiveFilters(filters: LeadListFilters): boolean {
  return (
    filters.statuses.length > 0 ||
    filters.source !== "" ||
    filters.salespersonId !== "" ||
    filters.projectType !== "" ||
    filters.possibleSpam ||
    filters.q !== ""
  );
}
