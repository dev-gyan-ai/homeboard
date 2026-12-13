import { infiniteQueryOptions, queryOptions } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import { estimateKeys } from "../header/queries";
import type { EstimateListFilters } from "./filters";

export type EstimateListItem = components["schemas"]["EstimateListItem"];
export type EstimateListPage = components["schemas"]["EstimateListPage"];

export const ESTIMATES_PAGE_SIZE = 50;

/** `GET /api/v1/estimates` (S2-013): key under `["org", orgId, "estimates"]` so writes refresh it. */
export function estimatesInfiniteQuery(orgId: string, filters: EstimateListFilters) {
  return infiniteQueryOptions({
    queryKey: [...estimateKeys.all(orgId), "list", filters] as const,
    queryFn: async ({ pageParam }): Promise<EstimateListPage> =>
      unwrapJson(
        await api.GET("/api/v1/estimates", {
          params: {
            query: {
              status: filters.statuses,
              owner_type: filters.ownerType || null,
              q: filters.q || null,
              sort: filters.sort,
              order: filters.order,
              cursor: pageParam ?? null,
              limit: ESTIMATES_PAGE_SIZE,
            },
          },
          headers: orgHeaders(orgId),
        }),
      ),
    ...cursorPageParams,
  });
}

export type OwnerMatch = { id: string; name: string; detail: string | null };

const PICKER_LIMIT = 10;

/** Leads (`GET /api/v1/leads?q=`) or projects (`GET /api/v1/projects?q=`) for the New estimate picker. */
export function ownerMatchesQuery(orgId: string, kind: "lead" | "project", q: string) {
  return queryOptions({
    queryKey: [...estimateKeys.all(orgId), "owner-search", kind, q] as const,
    queryFn: async (): Promise<OwnerMatch[]> => {
      if (kind === "lead") {
        const page = unwrapJson(
          await api.GET("/api/v1/leads", {
            params: { query: { q: q || null, limit: PICKER_LIMIT } },
            headers: orgHeaders(orgId),
          }),
        );
        return page.items.map((lead) => ({ id: lead.id, name: lead.title, detail: lead.address }));
      }
      const page = unwrapJson(
        await api.GET("/api/v1/projects", {
          params: { query: { q: q || null, limit: PICKER_LIMIT } },
          headers: orgHeaders(orgId),
        }),
      );
      return page.items.map((project) => ({
        id: project.id,
        name: project.name,
        detail: project.number,
      }));
    },
  });
}
