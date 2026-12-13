import { useQueries } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { LEAD_STATUSES, type LeadStatus } from "../options";
import type { LeadPage } from "../queries";
import { boardColumnQuery, type BoardFilters } from "./boardQueries";

export type BoardColumnData = {
  status: LeadStatus;
  page: LeadPage | undefined;
  isPending: boolean;
  isError: boolean;
};

/** Six list calls in parallel, one per stage (S1-004 AC1, AC2, AC7). */
export function useBoard(filters: BoardFilters, enabled = true) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const results = useQueries({
    queries: LEAD_STATUSES.map((status) => ({
      ...boardColumnQuery(orgId, status, filters),
      enabled,
    })),
  });
  const columns: BoardColumnData[] = LEAD_STATUSES.map((status, i) => ({
    status,
    page: results[i]?.data,
    isPending: results[i]?.isPending ?? true,
    isError: results[i]?.isError ?? false,
  }));
  return {
    columns,
    isPending: columns.some((c) => c.isPending),
    isError: columns.some((c) => c.isError),
    refetch: () => Promise.all(results.map((r) => r.refetch())),
  };
}
