import { queryOptions, useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import { orgHeaders } from "@/features/orgs/queries";
import { estimateKeys } from "../header/queries";
import type { EstimateSheet } from "./types";

export const sheetKey = (orgId: string, estimateId: string) =>
  [...estimateKeys.detail(orgId, estimateId), "sheet"] as const;

export function sheetQuery(orgId: string, estimateId: string) {
  return queryOptions({
    queryKey: sheetKey(orgId, estimateId),
    queryFn: async (): Promise<EstimateSheet> =>
      unwrapJson(
        await api.GET("/api/v1/estimates/{estimate_id}/sheet", {
          params: { path: { estimate_id: estimateId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

/** `GET /api/v1/estimates/{id}/sheet`: groups, lines and server-computed totals. */
export function useEstimateSheet(estimateId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery(sheetQuery(orgId, estimateId));
}
