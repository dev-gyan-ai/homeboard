import {
  infiniteQueryOptions,
  queryOptions,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import type { LeadListFilters } from "./filters";
import type { LeadStatus } from "./options";
import type { LeadPayload } from "./schemas";

export type Lead = components["schemas"]["LeadOut"];
export type LeadListItem = components["schemas"]["LeadListItem"];
export type LeadPage = components["schemas"]["LeadPage"];
export type LeadContact = components["schemas"]["LeadContactOut"];

/**
 * Every leads key starts with `["org", orgId, "leads"]`; each mutation invalidates that prefix,
 * which also refreshes the S1-004 board and the S1-005 timeline.
 */
export const leadKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "leads"] as const,
  list: (orgId: string, filters: LeadListFilters) =>
    [...leadKeys.all(orgId), "list", filters] as const,
  detail: (orgId: string, id: string) => [...leadKeys.all(orgId), id] as const,
};

const PAGE_SIZE = 50;

/** `GET /api/v1/leads` with filters, sort and cursor (S1-003 AC4). */
export function leadsInfiniteQuery(orgId: string, filters: LeadListFilters, limit = PAGE_SIZE) {
  return infiniteQueryOptions({
    queryKey: leadKeys.list(orgId, filters),
    queryFn: async ({ pageParam }): Promise<LeadPage> =>
      unwrapJson(
        await api.GET("/api/v1/leads", {
          params: {
            query: {
              status: filters.statuses.length > 0 ? filters.statuses : null,
              source: filters.source || null,
              salesperson_id: filters.salespersonId || null,
              project_type: filters.projectType || null,
              q: filters.q || null,
              possible_spam: filters.possibleSpam ? true : undefined,
              sort: filters.sort,
              order: filters.order,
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

export function leadQuery(orgId: string, id: string) {
  return queryOptions({
    queryKey: leadKeys.detail(orgId, id),
    queryFn: async (): Promise<Lead> =>
      unwrapJson(
        await api.GET("/api/v1/leads/{lead_id}", {
          params: { path: { lead_id: id } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

function useLeadsInvalidation() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return {
    orgId,
    invalidate: () => queryClient.invalidateQueries({ queryKey: leadKeys.all(orgId) }),
    queryClient,
  };
}

export function useCreateLead() {
  const { orgId, invalidate } = useLeadsInvalidation();
  return useMutation({
    mutationFn: async (body: LeadPayload): Promise<Lead> =>
      unwrapJson(await api.POST("/api/v1/leads", { body, headers: orgHeaders(orgId) })),
    onSuccess: async () => {
      await invalidate();
    },
  });
}

export function useUpdateLead(leadId: string) {
  const { orgId, invalidate, queryClient } = useLeadsInvalidation();
  return useMutation({
    mutationFn: async (body: Partial<LeadPayload>): Promise<Lead> =>
      unwrapJson(
        await api.PATCH("/api/v1/leads/{lead_id}", {
          params: { path: { lead_id: leadId } },
          body,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async (lead) => {
      queryClient.setQueryData(leadKeys.detail(orgId, leadId), lead);
      await invalidate();
    },
  });
}

export function useChangeLeadStatus(leadId: string) {
  const { orgId, invalidate, queryClient } = useLeadsInvalidation();
  return useMutation({
    mutationFn: async (input: { status: LeadStatus; lostReason?: string | null }): Promise<Lead> =>
      unwrapJson(
        await api.POST("/api/v1/leads/{lead_id}/status", {
          params: { path: { lead_id: leadId } },
          body: {
            status: input.status,
            lost_reason: input.status === "lost" ? (input.lostReason ?? null) : null,
          },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async (lead) => {
      queryClient.setQueryData(leadKeys.detail(orgId, leadId), lead);
      await invalidate();
    },
  });
}

export function useArchiveLead(leadId: string) {
  const { orgId, queryClient } = useLeadsInvalidation();
  return useMutation({
    mutationFn: async () => {
      unwrap(
        await api.DELETE("/api/v1/leads/{lead_id}", {
          params: { path: { lead_id: leadId } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: async () => {
      // Mark everything stale without refetching now: the open detail would only answer 404
      // before the caller navigates away. Lists refetch when they mount.
      await queryClient.invalidateQueries({ queryKey: leadKeys.all(orgId), refetchType: "none" });
    },
  });
}

/** Marks a lead as seen (opening it). Quiet: the user never waits on it. */
export function useAcknowledgeLead(leadId: string) {
  const { orgId, invalidate } = useLeadsInvalidation();
  return useMutation({
    mutationFn: async () => {
      unwrap(
        await api.POST("/api/v1/leads/{lead_id}/acknowledge", {
          params: { path: { lead_id: leadId } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: async () => {
      await invalidate();
    },
  });
}

/** How many possible-spam leads wait for an Owner or PM (one request for `total_count`). */
export function spamCountQuery(orgId: string) {
  return queryOptions({
    queryKey: [...leadKeys.all(orgId), "spam-count"] as const,
    queryFn: async (): Promise<number> => {
      const page = unwrapJson(
        await api.GET("/api/v1/leads", {
          params: { query: { possible_spam: true, limit: 1 } },
          headers: orgHeaders(orgId),
        }),
      );
      return page.total_count;
    },
  });
}

/** "Not spam": the lead joins the pipeline as New and gets a contact from what was typed. */
export function useMarkNotSpam() {
  const { orgId, invalidate, queryClient } = useLeadsInvalidation();
  return useMutation({
    mutationFn: async (leadId: string): Promise<Lead> =>
      unwrapJson(
        await api.POST("/api/v1/leads/{lead_id}/not-spam", {
          params: { path: { lead_id: leadId } },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async (lead) => {
      queryClient.setQueryData(leadKeys.detail(orgId, lead.id), lead);
      await invalidate();
    },
  });
}
