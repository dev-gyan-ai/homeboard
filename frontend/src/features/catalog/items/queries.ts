import {
  infiniteQueryOptions,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import type { CostType } from "./costTypes";

export type CatalogItem = components["schemas"]["CatalogItemOut"];
export type CatalogItemCreatePayload = components["schemas"]["CatalogItemCreate"];
export type CatalogItemUpdatePayload = components["schemas"]["CatalogItemUpdate"];

export type ItemFilters = {
  q: string;
  costType: CostType | "";
  costCodeId: string;
  includeArchived: boolean;
  sort: "name" | "cost_code";
};

export const EMPTY_FILTERS: ItemFilters = {
  q: "",
  costType: "",
  costCodeId: "",
  includeArchived: false,
  sort: "name",
};

const PAGE_SIZE = 50;

export const itemKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "catalog", "items"] as const,
  list: (orgId: string, filters: ItemFilters) => [...itemKeys.all(orgId), filters] as const,
};

/** `GET /api/v1/catalog/items`, paged with a cursor (a division filter includes its sub-codes). */
export function itemsInfiniteQuery(orgId: string, filters: ItemFilters, limit = PAGE_SIZE) {
  return infiniteQueryOptions({
    queryKey: itemKeys.list(orgId, filters),
    queryFn: async ({ pageParam }) =>
      unwrapJson(
        await api.GET("/api/v1/catalog/items", {
          params: {
            query: {
              q: filters.q || null,
              cost_type: filters.costType || null,
              cost_code_id: filters.costCodeId || null,
              include_descendants: true,
              include_archived: filters.includeArchived,
              sort: filters.sort,
              order: "asc",
              cursor: pageParam ?? null,
              limit,
            },
          },
          headers: orgHeaders(orgId),
        }),
      ),
    ...cursorPageParams,
  });
}

function useItemInvalidation() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return {
    orgId,
    invalidate: () => queryClient.invalidateQueries({ queryKey: itemKeys.all(orgId) }),
  };
}

export function useCreateItem() {
  const { orgId, invalidate } = useItemInvalidation();
  return useMutation({
    mutationFn: async (body: CatalogItemCreatePayload): Promise<CatalogItem> =>
      unwrapJson(await api.POST("/api/v1/catalog/items", { body, headers: orgHeaders(orgId) })),
    onSuccess: invalidate,
  });
}

export function useUpdateItem(id: string) {
  const { orgId, invalidate } = useItemInvalidation();
  return useMutation({
    mutationFn: async (body: CatalogItemUpdatePayload): Promise<CatalogItem> =>
      unwrapJson(
        await api.PATCH("/api/v1/catalog/items/{item_id}", {
          params: { path: { item_id: id } },
          body,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useArchiveItem() {
  const { orgId, invalidate } = useItemInvalidation();
  return useMutation({
    mutationFn: async (id: string): Promise<void> => {
      unwrap(
        await api.DELETE("/api/v1/catalog/items/{item_id}", {
          params: { path: { item_id: id } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: invalidate,
  });
}

export function useRestoreItem() {
  const { orgId, invalidate } = useItemInvalidation();
  return useMutation({
    mutationFn: async (id: string): Promise<CatalogItem> =>
      unwrapJson(
        await api.POST("/api/v1/catalog/items/{item_id}/restore", {
          params: { path: { item_id: id } },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: invalidate,
  });
}
