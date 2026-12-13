import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import { orgHeaders } from "@/features/orgs/queries";
import { leadKeys, type LeadPage } from "../queries";
import {
  LEAD_SOURCES,
  PROJECT_TYPES,
  type LeadSource,
  type LeadStatus,
  type ProjectType,
} from "../options";

/** The board's own filters (S1-004 AC6), the shared subset of the list filters. */
export type BoardFilters = {
  salespersonId: string;
  source: LeadSource | "";
  projectType: ProjectType | "";
};

export const EMPTY_BOARD_FILTERS: BoardFilters = { salespersonId: "", source: "", projectType: "" };

/** Open columns hold at most this many cards (the API's page maximum); a safety limit. */
export const OPEN_COLUMN_LIMIT = 100;
/** Won and Lost show only the most recent cards (S1-004 AC7). */
export const CLOSED_COLUMN_LIMIT = 20;

export function columnLimit(status: LeadStatus): number {
  return status === "won" || status === "lost" ? CLOSED_COLUMN_LIMIT : OPEN_COLUMN_LIMIT;
}

/**
 * Board column keys sit under the leads prefix, so any lead mutation elsewhere refreshes the board.
 * They have their own `"board"` segment: a column is a plain page, never an infinite query, and
 * must not share a cache entry with the list's infinite queries.
 */
export const boardKeys = {
  all: (orgId: string) => [...leadKeys.all(orgId), "board"] as const,
  column: (orgId: string, status: LeadStatus, filters: BoardFilters) =>
    [...boardKeys.all(orgId), status, filters] as const,
};

/** One column: newest first, with the exact `total_count` and `estimated_value_total` (AC2). */
export function boardColumnQuery(orgId: string, status: LeadStatus, filters: BoardFilters) {
  return queryOptions({
    queryKey: boardKeys.column(orgId, status, filters),
    queryFn: async (): Promise<LeadPage> =>
      unwrapJson(
        await api.GET("/api/v1/leads", {
          params: {
            query: {
              status: [status],
              source: filters.source || null,
              salesperson_id: filters.salespersonId || null,
              project_type: filters.projectType || null,
              sort: "created_at",
              order: "desc",
              limit: columnLimit(status),
            },
          },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

// Bad values in the URL are ignored rather than sent to the API (a 422 would blank the board).
const searchSchema = z.object({
  salespersonId: z.uuid().optional().catch(undefined),
  source: z.enum(LEAD_SOURCES).optional().catch(undefined),
  projectType: z.enum(PROJECT_TYPES).optional().catch(undefined),
});

export function parseBoardSearch(raw: unknown): BoardFilters {
  const parsed = searchSchema.safeParse(raw ?? {});
  if (!parsed.success) return EMPTY_BOARD_FILTERS;
  return {
    salespersonId: parsed.data.salespersonId ?? "",
    source: parsed.data.source ?? "",
    projectType: parsed.data.projectType ?? "",
  };
}
