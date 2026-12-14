import {
  infiniteQueryOptions,
  queryOptions,
  useMutation,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { ApiError, unwrap, unwrapJson } from "@/api/errors";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import { estimateKeys, type Estimate, type EstimateOwner } from "../header/queries";
import type { Template, TemplateSheet } from "./types";

export const TEMPLATES_PAGE_SIZE = 50;

/** Every template key starts with `["org", orgId, "estimate-templates"]`. */
export const templateKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "estimate-templates"] as const,
  list: (orgId: string, q: string) => [...templateKeys.all(orgId), "list", q] as const,
  sheet: (orgId: string, id: string) => [...templateKeys.all(orgId), id, "sheet"] as const,
};

/** `GET /api/v1/estimate-templates`: active templates by name; `q` searches the name. */
export function templatesInfiniteQuery(orgId: string, q: string) {
  return infiniteQueryOptions({
    queryKey: templateKeys.list(orgId, q),
    queryFn: async ({ pageParam }) =>
      unwrapJson(
        await api.GET("/api/v1/estimate-templates", {
          params: {
            query: { q: q || null, cursor: pageParam ?? null, limit: TEMPLATES_PAGE_SIZE },
          },
          headers: orgHeaders(orgId),
        }),
      ),
    ...cursorPageParams,
  });
}

export function templateSheetQuery(orgId: string, id: string) {
  return queryOptions({
    queryKey: templateKeys.sheet(orgId, id),
    queryFn: async (): Promise<TemplateSheet> =>
      unwrapJson(
        await api.GET("/api/v1/estimate-templates/{template_id}/sheet", {
          params: { path: { template_id: id } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

/** Plain wording for template errors; never the server's own text. */
export function templateErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.code === "template_name_taken") return "A template with this name already exists.";
    if (err.code === "template_stale") return "This template changed, reload to continue";
    if (err.code === "owner_required") return "Choose a lead or a project first.";
    if (err.status === 403) return "You don't have permission to change templates.";
    if (err.status === 404)
      return "This template, estimate, lead or project is no longer available.";
  }
  return fallback;
}

function refreshTemplates(queryClient: QueryClient, orgId: string) {
  return queryClient.invalidateQueries({ queryKey: templateKeys.all(orgId) });
}

/** `POST /api/v1/estimate-templates/from-estimate` (AC1). */
export function useSaveAsTemplate() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      estimateId: string;
      name: string;
      description: string;
    }): Promise<Template> =>
      unwrapJson(
        await api.POST("/api/v1/estimate-templates/from-estimate", {
          body: {
            estimate_id: input.estimateId,
            name: input.name,
            description: input.description || null,
          },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: () => refreshTemplates(queryClient, orgId),
  });
}

/** `POST /api/v1/estimate-templates/{id}/start`: a new v1 Draft estimate on a lead or project (AC3). */
export function useStartFromTemplate() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      templateId: string;
      owner: EstimateOwner;
      name: string;
    }): Promise<Estimate> =>
      unwrapJson(
        await api.POST("/api/v1/estimate-templates/{template_id}/start", {
          params: { path: { template_id: input.templateId } },
          body: {
            lead_id: input.owner.type === "lead" ? input.owner.id : null,
            project_id: input.owner.type === "project" ? input.owner.id : null,
            name: input.name,
          },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async (estimate) => {
      queryClient.setQueryData(estimateKeys.detail(orgId, estimate.id), estimate);
      await queryClient.invalidateQueries({ queryKey: estimateKeys.all(orgId) });
    },
  });
}

export type TemplateChanges = {
  name?: string;
  description?: string | null;
};

/** `DELETE /api/v1/estimate-templates/{id}`: archives (never deletes). */
export function useArchiveTemplate() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (templateId: string): Promise<void> => {
      unwrap(
        await api.DELETE("/api/v1/estimate-templates/{template_id}", {
          params: { path: { template_id: templateId } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: (_data, templateId) => {
      queryClient.removeQueries({ queryKey: templateKeys.sheet(orgId, templateId) });
      return refreshTemplates(queryClient, orgId);
    },
  });
}
