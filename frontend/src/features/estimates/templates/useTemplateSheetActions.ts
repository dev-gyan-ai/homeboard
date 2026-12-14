import { useCallback, useMemo } from "react";
import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { api } from "@/api/client";
import { ApiError, unwrapJson } from "@/api/errors";
import { orgHeaders } from "@/features/orgs/queries";
import type { SheetActions } from "../sheet/actions";
import {
  templateKeys,
  templateSheetQuery,
  templateErrorMessage,
  type TemplateChanges,
} from "./queries";
import type { TemplateSheet } from "./types";

/** One promise chain per template: edits run one at a time, each with the newest `lock_version`. */
const queues = new Map<string, Promise<void>>();

/**
 * Runs one template mutation after every earlier one for the same template finished. `run`
 * gets the cached `lock_version` as `base_version` and returns the sheet the server answered
 * with, which replaces the cache. Nothing is retried.
 */
export function enqueueTemplateMutation(
  queryClient: QueryClient,
  orgId: string,
  templateId: string,
  run: (baseVersion: number) => Promise<TemplateSheet>,
): Promise<void> {
  const queueKey = `${orgId}:${templateId}`;
  const key = templateKeys.sheet(orgId, templateId);
  const previous = queues.get(queueKey) ?? Promise.resolve();
  const task = previous.then(async () => {
    const cached =
      queryClient.getQueryData<TemplateSheet>(key) ??
      (await queryClient.query({ ...templateSheetQuery(orgId, templateId), staleTime: "static" }));
    let sheet: TemplateSheet;
    try {
      sheet = await run(cached.template.lock_version);
    } catch (err) {
      if (err instanceof ApiError && err.code === "template_stale") {
        toast.error(templateErrorMessage(err, ""), {
          action: {
            label: "Reload",
            onClick: () => {
              void queryClient.invalidateQueries({ queryKey: templateKeys.all(orgId) });
            },
          },
        });
      }
      throw err;
    }
    queryClient.setQueryData(key, sheet);
    // Lists show the line count and total; refresh them but not the sheet we just stored.
    void queryClient.invalidateQueries({
      queryKey: templateKeys.all(orgId),
      predicate: (query) => query.queryKey[3] === "list",
    });
  });
  const tail = task.catch(() => undefined);
  queues.set(queueKey, tail);
  void tail.then(() => {
    if (queues.get(queueKey) === tail) queues.delete(queueKey);
  });
  return task;
}

function useEnqueue(templateId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useCallback(
    (run: (baseVersion: number) => Promise<TemplateSheet>) =>
      enqueueTemplateMutation(queryClient, orgId, templateId, run),
    [queryClient, orgId, templateId],
  );
}

/** The sheet actions of a template: the same interface as an estimate, on the template routes. */
export function useTemplateSheetActions(templateId: string): SheetActions {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const enqueue = useEnqueue(templateId);
  return useMemo<SheetActions>(() => {
    const headers = orgHeaders(orgId);
    const template_id = templateId;
    return {
      addGroup: ({ name, costCodeId }) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimate-templates/{template_id}/groups", {
              params: { path: { template_id } },
              body: { name: name ?? null, cost_code_id: costCodeId ?? null, base_version },
              headers,
            }),
          ),
        ),
      renameGroup: (group_id, name) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.PATCH("/api/v1/estimate-template-groups/{group_id}", {
              params: { path: { group_id } },
              body: { name, base_version },
              headers,
            }),
          ),
        ),
      deleteGroup: (group_id) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.DELETE("/api/v1/estimate-template-groups/{group_id}", {
              params: { path: { group_id }, query: { base_version } },
              headers,
            }),
          ),
        ),
      reorderGroups: (group_ids) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimate-templates/{template_id}/groups/reorder", {
              params: { path: { template_id } },
              body: { group_ids, base_version },
              headers,
            }),
          ),
        ),
      addLine: (draft) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimate-templates/{template_id}/lines", {
              params: { path: { template_id } },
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
            await api.PATCH("/api/v1/estimate-template-lines/{line_id}", {
              params: { path: { line_id } },
              body: { ...patch, base_version },
              headers,
            }),
          ),
        ),
      deleteLine: (line_id) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.DELETE("/api/v1/estimate-template-lines/{line_id}", {
              params: { path: { line_id }, query: { base_version } },
              headers,
            }),
          ),
        ),
      duplicateLine: (line_id) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimate-template-lines/{line_id}/duplicate", {
              params: { path: { line_id } },
              body: { base_version },
              headers,
            }),
          ),
        ),
      moveLine: (line_id, group_id, position) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.POST("/api/v1/estimate-template-lines/{line_id}/move", {
              params: { path: { line_id } },
              body: { group_id, position, base_version },
              headers,
            }),
          ),
        ),
      setGlobalMarkup: (value) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.PATCH("/api/v1/estimate-templates/{template_id}", {
              params: { path: { template_id } },
              body: { global_markup_pct: value, base_version },
              headers,
            }),
          ),
        ),
      setTaxRate: (value) =>
        enqueue(async (base_version) =>
          unwrapJson(
            await api.PATCH("/api/v1/estimate-templates/{template_id}", {
              params: { path: { template_id } },
              body: { tax_rate_pct: value, base_version },
              headers,
            }),
          ),
        ),
    };
  }, [orgId, templateId, enqueue]);
}

/** Saves name, description or global markup in the template header, through the same queue. */
export function useUpdateTemplateHeader(templateId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const enqueue = useEnqueue(templateId);
  return useMutation({
    mutationFn: async (changes: {
      name?: string;
      description?: string | null;
      global_markup_pct?: string;
    }): Promise<void> => {
      await enqueue(async (base_version) =>
        unwrapJson(
          await api.PATCH("/api/v1/estimate-templates/{template_id}", {
            params: { path: { template_id: templateId } },
            body: { ...changes, base_version },
            headers: orgHeaders(orgId),
          }),
        ),
      );
    },
  });
}

/** Rename or change the description from the list, through the same per-template queue. */
export function useUpdateTemplateDetails() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: { templateId: string; changes: TemplateChanges }): Promise<void> => {
      await enqueueTemplateMutation(queryClient, orgId, input.templateId, async (base_version) =>
        unwrapJson(
          await api.PATCH("/api/v1/estimate-templates/{template_id}", {
            params: { path: { template_id: input.templateId } },
            body: { ...input.changes, base_version },
            headers: orgHeaders(orgId),
          }),
        ),
      );
    },
  });
}
