import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";

export type CostCode = components["schemas"]["CostCodeOut"];
export type CostCodeCreatePayload = components["schemas"]["CostCodeCreate"];
export type CostCodeUpdatePayload = components["schemas"]["CostCodeUpdate"];

const STALE_MS = 60_000;

export const costCodeKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "catalog"] as const,
  list: (orgId: string, includeArchived: boolean) =>
    [...orgKeys.org(orgId), "catalog", "cost-codes", { includeArchived }] as const,
};

/** The whole tree, flat and in pre-order (`GET /api/v1/catalog/cost-codes`). */
export function costCodesQuery(orgId: string, includeArchived = false) {
  return queryOptions({
    queryKey: costCodeKeys.list(orgId, includeArchived),
    staleTime: STALE_MS,
    queryFn: async (): Promise<CostCode[]> =>
      unwrapJson(
        await api.GET("/api/v1/catalog/cost-codes", {
          params: { query: { include_archived: includeArchived } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

export function useCostCodes(includeArchived = false, enabled = true) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery({ ...costCodesQuery(orgId, includeArchived), enabled });
}

function useCatalogInvalidation() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return {
    orgId,
    invalidate: () => queryClient.invalidateQueries({ queryKey: costCodeKeys.all(orgId) }),
  };
}

export function useCreateCostCode() {
  const { orgId, invalidate } = useCatalogInvalidation();
  return useMutation({
    mutationFn: async (body: CostCodeCreatePayload): Promise<CostCode> =>
      unwrapJson(
        await api.POST("/api/v1/catalog/cost-codes", { body, headers: orgHeaders(orgId) }),
      ),
    onSuccess: invalidate,
  });
}

export function useUpdateCostCode(id: string) {
  const { orgId, invalidate } = useCatalogInvalidation();
  return useMutation({
    mutationFn: async (body: CostCodeUpdatePayload): Promise<CostCode> =>
      unwrapJson(
        await api.PATCH("/api/v1/catalog/cost-codes/{cost_code_id}", {
          params: { path: { cost_code_id: id } },
          body,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useArchiveCostCode() {
  const { orgId, invalidate } = useCatalogInvalidation();
  return useMutation({
    mutationFn: async (id: string): Promise<void> => {
      unwrap(
        await api.DELETE("/api/v1/catalog/cost-codes/{cost_code_id}", {
          params: { path: { cost_code_id: id } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: invalidate,
  });
}

export function useRestoreCostCode() {
  const { orgId, invalidate } = useCatalogInvalidation();
  return useMutation({
    mutationFn: async (id: string): Promise<CostCode> =>
      unwrapJson(
        await api.POST("/api/v1/catalog/cost-codes/{cost_code_id}/restore", {
          params: { path: { cost_code_id: id } },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: invalidate,
  });
}
