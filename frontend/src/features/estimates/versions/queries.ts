import { queryOptions, useQuery } from "@tanstack/react-query";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useRouteContext } from "@tanstack/react-router";
import { useCallback, useState } from "react";
import { api } from "@/api/client";
import { ApiError, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders } from "@/features/orgs/queries";
import { estimateErrorMessage, estimateKeys, type Estimate } from "../header/queries";
import { useEnqueueSheetMutation } from "../sheet/useEstimateSheetActions";

export type EstimateVersion = components["schemas"]["EstimateVersionOut"];
export type StatusAction = "mark-sent" | "mark-accepted" | "reopen" | "new-version";

export const versionsKey = (orgId: string, estimateId: string) =>
  [...estimateKeys.detail(orgId, estimateId), "versions"] as const;

/** `GET /api/v1/estimates/{id}/versions`: the whole chain, oldest first (needs financials.view). */
export function versionsQuery(orgId: string, estimateId: string) {
  return queryOptions({
    queryKey: versionsKey(orgId, estimateId),
    queryFn: async (): Promise<EstimateVersion[]> =>
      unwrapJson(
        await api.GET("/api/v1/estimates/{estimate_id}/versions", {
          params: { path: { estimate_id: estimateId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

export function useVersions(estimateId: string, enabled: boolean) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery({ ...versionsQuery(orgId, estimateId), enabled });
}

/** Plain wording for status-change errors; never the raw server text. */
export function statusErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.code === "invalid_transition") {
    return "This estimate has already changed status. Reload to see its current state.";
  }
  return estimateErrorMessage(err, fallback);
}

async function post(orgId: string, estimateId: string, action: StatusAction, baseVersion: number) {
  const args = {
    params: { path: { estimate_id: estimateId } },
    body: { base_version: baseVersion },
    headers: orgHeaders(orgId),
  };
  switch (action) {
    case "mark-sent":
      return unwrapJson(await api.POST("/api/v1/estimates/{estimate_id}/mark-sent", args));
    case "mark-accepted":
      return unwrapJson(await api.POST("/api/v1/estimates/{estimate_id}/mark-accepted", args));
    case "reopen":
      return unwrapJson(await api.POST("/api/v1/estimates/{estimate_id}/reopen", args));
    case "new-version":
      return unwrapJson(await api.POST("/api/v1/estimates/{estimate_id}/new-version", args));
  }
}

/**
 * Runs a status action through the sheet queue (so it waits for pending edits and sends the
 * newest `lock_version`), refreshes the sheet, header, lists and versions, and for "new-version"
 * opens the new Draft. Only one action runs at a time.
 */
export function useStatusAction(estimate: Estimate) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const enqueue = useEnqueueSheetMutation(estimate.id);
  const [pending, setPending] = useState<StatusAction | null>(null);

  const run = useCallback(
    async (action: StatusAction): Promise<Estimate> => {
      setPending(action);
      const results: Estimate[] = [];
      try {
        await enqueue(async (baseVersion) => {
          results.push(await post(orgId, estimate.id, action, baseVersion));
          return unwrapJson(
            await api.GET("/api/v1/estimates/{estimate_id}/sheet", {
              params: { path: { estimate_id: estimate.id } },
              headers: orgHeaders(orgId),
            }),
          );
        });
      } catch (err) {
        // The change was saved but the follow-up sheet fetch failed: treat it as done and refresh.
        if (results.length === 0) throw err;
        void queryClient.invalidateQueries({ queryKey: estimateKeys.all(orgId) });
      } finally {
        setPending(null);
      }
      const done = results[0];
      if (!done) throw new Error("No estimate returned");
      if (action === "new-version") {
        await navigate({ to: "/estimates/$estimateId", params: { estimateId: done.id } });
      }
      return done;
    },
    [enqueue, estimate.id, navigate, orgId, queryClient],
  );
  return { run, pending };
}
