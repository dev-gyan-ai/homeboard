import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { templateKeys } from "@/features/estimates/templates/queries";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";

export type StarterPack = components["schemas"]["StarterPackOut"];
export type AppliedPack = components["schemas"]["AppliedPackOut"];
export type PackApplyResult = components["schemas"]["PackApplyResult"];
export type SkippedPackRow = components["schemas"]["SkippedPackRow"];
export type PackId = components["schemas"]["PackId"];

export const starterPackKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "starter-packs"] as const,
  list: (orgId: string) => [...starterPackKeys.all(orgId), "list"] as const,
  applied: (orgId: string) => [...starterPackKeys.all(orgId), "applied"] as const,
};

/** `GET /api/v1/starter-packs`: the available starter sets (static; needs `org.manage`). */
export function starterPacksQuery(orgId: string, enabled = true) {
  return queryOptions({
    queryKey: starterPackKeys.list(orgId),
    enabled,
    staleTime: 5 * 60_000,
    queryFn: async (): Promise<StarterPack[]> =>
      unwrapJson(await api.GET("/api/v1/starter-packs", { headers: orgHeaders(orgId) })),
  });
}

/** `GET /api/v1/starter-packs/applied`: what this organization has loaded, newest first. */
export function appliedPacksQuery(orgId: string, enabled = true) {
  return queryOptions({
    queryKey: starterPackKeys.applied(orgId),
    enabled,
    queryFn: async (): Promise<AppliedPack[]> =>
      unwrapJson(await api.GET("/api/v1/starter-packs/applied", { headers: orgHeaders(orgId) })),
  });
}

export function useStarterPacks(enabled: boolean) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery(starterPacksQuery(orgId, enabled));
}

export function useAppliedPacks(enabled: boolean) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery(appliedPacksQuery(orgId, enabled));
}

/** Loads a starter set, then refreshes cost codes, items, templates and the loaded history. */
export function useApplyPack() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (packId: PackId): Promise<PackApplyResult> =>
      unwrapJson(
        await api.POST("/api/v1/starter-packs/{pack_id}/apply", {
          params: { path: { pack_id: packId } },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: [...orgKeys.org(orgId), "catalog"] }),
        queryClient.invalidateQueries({ queryKey: templateKeys.all(orgId) }),
        queryClient.invalidateQueries({ queryKey: starterPackKeys.applied(orgId) }),
      ]);
    },
  });
}
