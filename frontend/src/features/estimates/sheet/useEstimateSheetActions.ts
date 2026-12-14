import { useCallback, useMemo } from "react";
import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { api } from "@/api/client";
import { ApiError, unwrapJson } from "@/api/errors";
import { orgHeaders } from "@/features/orgs/queries";
import { estimateKeys, STALE_MESSAGE, type HeaderChanges } from "../header/queries";
import type { SheetActions } from "./actions";
import { sheetKey, sheetQuery } from "./queries";
import type { EstimateSheet } from "./types";

/** One promise chain per estimate: edits run one at a time, each with the newest `lock_version`. */
const queues = new Map<string, Promise<void>>();

function sameKey(a: readonly unknown[], b: readonly unknown[]): boolean {
  return a.length === b.length && a.every((part, index) => part === b[index]);
}

/**
 * Runs one sheet mutation after every earlier one for the same estimate finished. `run`
 * receives the `base_version` (the cached `lock_version`) and must return the full sheet the
 * server answered with; that sheet replaces the cache and the estimate lists are refreshed.
 * Slot owners (S2-007, S2-009, S2-010) call it through `useEnqueueSheetMutation` so their
 * changes share the queue and the cache update. Nothing is retried.
 */
export function enqueueSheetMutation(
  queryClient: QueryClient,
  orgId: string,
  estimateId: string,
  run: (baseVersion: number) => Promise<EstimateSheet>,
): Promise<void> {
  const queueKey = `${orgId}:${estimateId}`;
  const key = sheetKey(orgId, estimateId);
  const detailKey = estimateKeys.detail(orgId, estimateId);
  const previous = queues.get(queueKey) ?? Promise.resolve();
  const task = previous.then(async () => {
    const cached =
      queryClient.getQueryData<EstimateSheet>(key) ??
      (await queryClient.query({ ...sheetQuery(orgId, estimateId), staleTime: "static" }));
    let sheet: EstimateSheet;
    try {
      sheet = await run(cached.estimate.lock_version);
    } catch (err) {
      if (err instanceof ApiError && err.code === "estimate_stale") {
        toast.error(STALE_MESSAGE, {
          action: {
            label: "Reload",
            onClick: () => {
              void queryClient.invalidateQueries({ queryKey: estimateKeys.all(orgId) });
            },
          },
        });
      } else if (err instanceof ApiError && err.code === "estimate_locked") {
        // The page turns read-only once the estimate and sheet are fetched again.
        void queryClient.invalidateQueries({ queryKey: estimateKeys.all(orgId) });
      }
      throw err;
    }
    queryClient.setQueryData(key, sheet);
    queryClient.setQueryData(detailKey, sheet.estimate);
    // The sheet and header are already fresh; refresh the lists and everything else.
    void queryClient.invalidateQueries({
      queryKey: estimateKeys.all(orgId),
      predicate: (query) => !sameKey(query.queryKey, key) && !sameKey(query.queryKey, detailKey),
    });
  });
  const tail = task.catch(() => undefined);
  queues.set(queueKey, tail);
  void tail.then(() => {
    if (queues.get(queueKey) === tail) queues.delete(queueKey);
  });
  return task;
}

/** `enqueueSheetMutation` bound to the current organization and estimate. */
export function useEnqueueSheetMutation(estimateId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useCallback(
    (run: (baseVersion: number) => Promise<EstimateSheet>) =>
      enqueueSheetMutation(queryClient, orgId, estimateId, run),
    [queryClient, orgId, estimateId],
  );
}

/** The sheet actions of an estimate. Every call sends `base_version` and updates the cache. */
export function useEstimateSheetActions(estimateId: string): SheetActions {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const enqueue = useEnqueueSheetMutation(estimateId);
  return useMemo<SheetActions>(() => {
    const headers = orgHeaders(orgId);
    const estimate_id = estimateId;
    return {
      addGroup: ({ name, costCodeId }) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimates/{estimate_id}/groups", {
              params: { path: { estimate_id } },
              body: { name: name ?? null, cost_code_id: costCodeId ?? null, base_version },
              headers,
            }),
          ),
        ),
      renameGroup: (group_id, name) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.PATCH("/api/v1/estimate-groups/{group_id}", {
              params: { path: { group_id } },
              body: { name, base_version },
              headers,
            }),
          ),
        ),
      deleteGroup: (group_id) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.DELETE("/api/v1/estimate-groups/{group_id}", {
              params: { path: { group_id }, query: { base_version } },
              headers,
            }),
          ),
        ),
      reorderGroups: (group_ids) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimates/{estimate_id}/groups/reorder", {
              params: { path: { estimate_id } },
              body: { group_ids, base_version },
              headers,
            }),
          ),
        ),
      addLine: (draft) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimates/{estimate_id}/lines", {
              params: { path: { estimate_id } },
              body: {
                group_id: draft.groupId ?? null,
                description: draft.description,
                cost_code_id: draft.costCodeId,
                quantity: draft.quantity,
                unit: draft.unit,
                unit_cost: draft.unitCost,
                markup_pct: draft.markupPct ?? null,
                line_type: "standard",
                is_included: false,
                base_version,
              },
              headers,
            }),
          ),
        ),
      updateLine: (line_id, patch) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.PATCH("/api/v1/estimate-lines/{line_id}", {
              params: { path: { line_id } },
              body: { ...patch, base_version },
              headers,
            }),
          ),
        ),
      deleteLine: (line_id) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.DELETE("/api/v1/estimate-lines/{line_id}", {
              params: { path: { line_id }, query: { base_version } },
              headers,
            }),
          ),
        ),
      duplicateLine: (line_id) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimate-lines/{line_id}/duplicate", {
              params: { path: { line_id } },
              body: { base_version },
              headers,
            }),
          ),
        ),
      moveLine: (line_id, group_id, position) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimate-lines/{line_id}/move", {
              params: { path: { line_id } },
              body: { group_id, position, base_version },
              headers,
            }),
          ),
        ),
      setGlobalMarkup: (value) =>
        enqueue(async (base_version) => {
          unwrapJson(
            await api.PATCH("/api/v1/estimates/{estimate_id}", {
              params: { path: { estimate_id } },
              body: { global_markup_pct: value, base_version },
              headers,
            }),
          );
          return unwrapJson(
            await api.GET("/api/v1/estimates/{estimate_id}/sheet", {
              params: { path: { estimate_id } },
              headers,
            }),
          );
        }),
      setTaxRate: (value) =>
        enqueue(async (base_version) => {
          unwrapJson(
            await api.PATCH("/api/v1/estimates/{estimate_id}", {
              params: { path: { estimate_id } },
              body: { tax_rate_pct: value, base_version },
              headers,
            }),
          );
          return unwrapJson(
            await api.GET("/api/v1/estimates/{estimate_id}/sheet", {
              params: { path: { estimate_id } },
              headers,
            }),
          );
        }),
    };
  }, [orgId, estimateId, enqueue]);
}

/**
 * Saves the name, global markup or tax rate in the header form. It joins the sheet queue so a
 * header save and a line save never race on `lock_version`, then refreshes the sheet.
 */
export function useUpdateEstimateHeader(estimateId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const enqueue = useEnqueueSheetMutation(estimateId);
  return useMutation({
    mutationFn: async (changes: HeaderChanges): Promise<void> => {
      await enqueue(async (base_version) => {
        unwrapJson(
          await api.PATCH("/api/v1/estimates/{estimate_id}", {
            params: { path: { estimate_id: estimateId } },
            body: { ...changes, base_version },
            headers: orgHeaders(orgId),
          }),
        );
        return unwrapJson(
          await api.GET("/api/v1/estimates/{estimate_id}/sheet", {
            params: { path: { estimate_id: estimateId } },
            headers: orgHeaders(orgId),
          }),
        );
      });
    },
  });
}
