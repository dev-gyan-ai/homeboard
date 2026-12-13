import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { api } from "@/api/client";
import { ApiError, unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";

export type Estimate = components["schemas"]["EstimateOut"];
export type EstimateSummary = components["schemas"]["EstimateSummaryOut"];
export type EstimateStatus = components["schemas"]["EstimateStatus"];
export type EstimateOwner = { type: "lead" | "project"; id: string };

/** Every estimates key starts with `["org", orgId, "estimates"]`; mutations invalidate that prefix. */
export const estimateKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "estimates"] as const,
  detail: (orgId: string, id: string) => [...estimateKeys.all(orgId), id] as const,
  owner: (orgId: string, owner: EstimateOwner) =>
    [...estimateKeys.all(orgId), "owner", owner] as const,
};

export const STALE_MESSAGE = "This estimate changed, reload to continue";

export function estimateQuery(orgId: string, id: string) {
  return queryOptions({
    queryKey: estimateKeys.detail(orgId, id),
    queryFn: async (): Promise<Estimate> =>
      unwrapJson(
        await api.GET("/api/v1/estimates/{estimate_id}", {
          params: { path: { estimate_id: id } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

/** `GET /api/v1/leads/{id}/estimates` or `GET /api/v1/projects/{id}/estimates`. */
export function ownerEstimatesQuery(orgId: string, owner: EstimateOwner) {
  return queryOptions({
    queryKey: estimateKeys.owner(orgId, owner),
    queryFn: async (): Promise<EstimateSummary[]> =>
      owner.type === "lead"
        ? unwrapJson(
            await api.GET("/api/v1/leads/{lead_id}/estimates", {
              params: { path: { lead_id: owner.id } },
              headers: orgHeaders(orgId),
            }),
          )
        : unwrapJson(
            await api.GET("/api/v1/projects/{project_id}/estimates", {
              params: { path: { project_id: owner.id } },
              headers: orgHeaders(orgId),
            }),
          ),
  });
}

function useEstimatesCache() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return {
    orgId,
    queryClient,
    invalidate: () => queryClient.invalidateQueries({ queryKey: estimateKeys.all(orgId) }),
  };
}

export function useCreateEstimate() {
  const { orgId, invalidate, queryClient } = useEstimatesCache();
  return useMutation({
    mutationFn: async (input: { name: string; owner: EstimateOwner }): Promise<Estimate> =>
      unwrapJson(
        await api.POST("/api/v1/estimates", {
          body: {
            name: input.name,
            lead_id: input.owner.type === "lead" ? input.owner.id : null,
            project_id: input.owner.type === "project" ? input.owner.id : null,
          },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async (estimate) => {
      queryClient.setQueryData(estimateKeys.detail(orgId, estimate.id), estimate);
      await invalidate();
    },
  });
}

/** A 409 `estimate_stale` becomes a toast with a Reload action that refetches. */
function useStaleToast() {
  const { orgId, queryClient } = useEstimatesCache();
  return (err: unknown) => {
    if (err instanceof ApiError && err.code === "estimate_stale") {
      toast.error(STALE_MESSAGE, {
        action: {
          label: "Reload",
          onClick: () => {
            void queryClient.invalidateQueries({ queryKey: estimateKeys.all(orgId) });
          },
        },
      });
    }
  };
}

export type HeaderChanges = {
  name?: string;
  global_markup_pct?: string;
};

/** Always sends `base_version` from the cached `lock_version` (optimistic concurrency). */
export function useUpdateEstimateHeader(estimateId: string) {
  const { orgId, invalidate, queryClient } = useEstimatesCache();
  const onStale = useStaleToast();
  return useMutation({
    mutationFn: async (changes: HeaderChanges): Promise<Estimate> => {
      const cached = queryClient.getQueryData<Estimate>(estimateKeys.detail(orgId, estimateId));
      return unwrapJson(
        await api.PATCH("/api/v1/estimates/{estimate_id}", {
          params: { path: { estimate_id: estimateId } },
          body: { ...changes, base_version: cached?.lock_version ?? null },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: async (estimate) => {
      queryClient.setQueryData(estimateKeys.detail(orgId, estimateId), estimate);
      await invalidate();
    },
    onError: onStale,
  });
}

export function useArchiveEstimate(estimateId: string) {
  const { orgId, queryClient } = useEstimatesCache();
  const onStale = useStaleToast();
  return useMutation({
    mutationFn: async () => {
      const cached = queryClient.getQueryData<Estimate>(estimateKeys.detail(orgId, estimateId));
      unwrap(
        await api.DELETE("/api/v1/estimates/{estimate_id}", {
          params: {
            path: { estimate_id: estimateId },
            query: { base_version: cached?.lock_version ?? null },
          },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: async () => {
      queryClient.removeQueries({ queryKey: estimateKeys.detail(orgId, estimateId) });
      await queryClient.invalidateQueries({ queryKey: estimateKeys.all(orgId) });
    },
    onError: onStale,
  });
}

/** Plain wording for estimate write errors; never the raw server text. */
export function estimateErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.code === "estimate_locked") {
      return "This estimate has been sent, so its details can't be changed.";
    }
    if (err.code === "estimate_stale") return STALE_MESSAGE;
    if (err.code === "estimate_not_archivable") {
      return "This estimate or an earlier version was sent, so it can't be archived.";
    }
    if (err.status === 403) return "You don't have permission to change estimates.";
    if (err.status === 404) return "This estimate, lead or project is no longer available.";
  }
  return fallback;
}
