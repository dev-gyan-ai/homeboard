import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders } from "@/features/orgs/queries";
import { leadKeys } from "../queries";

export type TimelineEntry = components["schemas"]["TimelineEntry"];
export type ActivityOut = components["schemas"]["ActivityOut"];
export type ActivityCreate = components["schemas"]["ActivityCreate"];
export type ActivityUpdate = components["schemas"]["ActivityUpdate"];
export type FollowUp = components["schemas"]["FollowUpOut"];
export type FollowUpSet = components["schemas"]["FollowUpSet"];
export type LeadFollowUpState = components["schemas"]["LeadFollowUpState"];
export type FollowUpScope = "mine" | "all";
export type ActivityKind = ActivityCreate["kind"];

/**
 * Every key sits under the S1-003 leads prefix `["org", orgId, "leads"]`, so a lead status change
 * refreshes the timeline, and every mutation here invalidates that prefix (lists, badges, board).
 */
export const activityKeys = {
  timeline: (orgId: string, leadId: string) =>
    [...leadKeys.all(orgId), leadId, "timeline"] as const,
  leadFollowUp: (orgId: string, leadId: string) =>
    [...leadKeys.all(orgId), leadId, "follow-up"] as const,
  followUpsDue: (orgId: string, scope: FollowUpScope) =>
    [...leadKeys.all(orgId), "follow-ups", scope] as const,
};

/** `GET /api/v1/leads/{lead_id}/timeline`: newest first, system and manual entries mixed. */
export function timelineQuery(orgId: string, leadId: string) {
  return queryOptions({
    queryKey: activityKeys.timeline(orgId, leadId),
    queryFn: async (): Promise<TimelineEntry[]> =>
      unwrapJson(
        await api.GET("/api/v1/leads/{lead_id}/timeline", {
          params: { path: { lead_id: leadId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

/** `GET /api/v1/leads/{lead_id}/follow-up`: the open follow-up and the org's today. */
export function leadFollowUpQuery(orgId: string, leadId: string) {
  return queryOptions({
    queryKey: activityKeys.leadFollowUp(orgId, leadId),
    queryFn: async (): Promise<LeadFollowUpState> =>
      unwrapJson(
        await api.GET("/api/v1/leads/{lead_id}/follow-up", {
          params: { path: { lead_id: leadId } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

/** `GET /api/v1/lead-follow-ups`: open follow-ups due within 7 days, each with its bucket. */
export function followUpsDueQuery(orgId: string, scope: FollowUpScope) {
  return queryOptions({
    queryKey: activityKeys.followUpsDue(orgId, scope),
    queryFn: async (): Promise<FollowUp[]> =>
      unwrapJson(
        await api.GET("/api/v1/lead-follow-ups", {
          params: { query: { scope } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

function useActivityInvalidation() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return {
    orgId,
    invalidate: () => queryClient.invalidateQueries({ queryKey: leadKeys.all(orgId) }),
  };
}

export function useAddActivity(leadId: string) {
  const { orgId, invalidate } = useActivityInvalidation();
  return useMutation({
    mutationFn: async (body: ActivityCreate): Promise<ActivityOut> =>
      unwrapJson(
        await api.POST("/api/v1/leads/{lead_id}/activities", {
          params: { path: { lead_id: leadId } },
          body,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async () => {
      await invalidate();
    },
  });
}

export function useUpdateActivity() {
  const { orgId, invalidate } = useActivityInvalidation();
  return useMutation({
    mutationFn: async (input: { id: string; body: ActivityUpdate }): Promise<ActivityOut> =>
      unwrapJson(
        await api.PATCH("/api/v1/lead-activities/{activity_id}", {
          params: { path: { activity_id: input.id } },
          body: input.body,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async () => {
      await invalidate();
    },
  });
}

export function useRemoveActivity() {
  const { orgId, invalidate } = useActivityInvalidation();
  return useMutation({
    mutationFn: async (id: string) => {
      unwrap(
        await api.DELETE("/api/v1/lead-activities/{activity_id}", {
          params: { path: { activity_id: id } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: async () => {
      await invalidate();
    },
  });
}

export function useSetFollowUp(leadId: string) {
  const { orgId, invalidate } = useActivityInvalidation();
  return useMutation({
    mutationFn: async (body: FollowUpSet): Promise<FollowUp> =>
      unwrapJson(
        await api.PUT("/api/v1/leads/{lead_id}/follow-up", {
          params: { path: { lead_id: leadId } },
          body,
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async () => {
      await invalidate();
    },
  });
}

export function useCompleteFollowUp() {
  const { orgId, invalidate } = useActivityInvalidation();
  return useMutation({
    mutationFn: async (id: string) => {
      unwrap(
        await api.POST("/api/v1/lead-follow-ups/{follow_up_id}/complete", {
          params: { path: { follow_up_id: id } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSettled: async () => {
      await invalidate();
    },
  });
}

export function useClearFollowUp() {
  const { orgId, invalidate } = useActivityInvalidation();
  return useMutation({
    mutationFn: async (id: string) => {
      unwrap(
        await api.DELETE("/api/v1/lead-follow-ups/{follow_up_id}", {
          params: { path: { follow_up_id: id } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSettled: async () => {
      await invalidate();
    },
  });
}
