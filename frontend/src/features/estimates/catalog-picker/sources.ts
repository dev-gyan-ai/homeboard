import { queryOptions } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders } from "@/features/orgs/queries";
import { estimateKeys } from "../header/queries";

export type CatalogSource = components["schemas"]["LineCatalogSourceOut"];

/** `["org", orgId, "estimates", estimateId, "catalog-sources"]`: refreshed whenever the sheet changes. */
export function catalogSourcesQuery(orgId: string, estimateId: string, enabled: boolean) {
  return queryOptions({
    queryKey: [...estimateKeys.detail(orgId, estimateId), "catalog-sources"] as const,
    enabled,
    queryFn: async (): Promise<CatalogSource[]> =>
      unwrapJson(
        await api.GET("/api/v1/estimates/{estimate_id}/catalog-sources", {
          params: { path: { estimate_id: estimateId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}
