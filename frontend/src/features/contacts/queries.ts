import {
  infiniteQueryOptions,
  queryOptions,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { ApiError, unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders, orgKeys } from "@/features/orgs/queries";
import { cursorPageParams } from "@/lib/pagination";
import type { ContactFormValues, ContactType } from "./schemas";
import { toContactPayload } from "./schemas";

export type Contact = components["schemas"]["ContactOut"];
export type ContactSummary = components["schemas"]["ContactSummary"];

export const contactKeys = {
  all: (orgId: string) => [...orgKeys.org(orgId), "contacts"] as const,
  list: (orgId: string, filters: ContactFilters) =>
    [...contactKeys.all(orgId), "list", filters] as const,
  detail: (orgId: string, id: string) => [...contactKeys.all(orgId), id] as const,
};

export type ContactFilters = { q: string; type: ContactType | "" };

const PAGE_SIZE = 50;

export function contactsInfiniteQuery(orgId: string, filters: ContactFilters, limit = PAGE_SIZE) {
  return infiniteQueryOptions({
    queryKey: contactKeys.list(orgId, filters),
    queryFn: async ({ pageParam }) =>
      unwrapJson(
        await api.GET("/api/v1/contacts", {
          params: {
            query: {
              q: filters.q || null,
              type: filters.type || null,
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

export function contactQuery(orgId: string, id: string) {
  return queryOptions({
    queryKey: contactKeys.detail(orgId, id),
    queryFn: async (): Promise<Contact> =>
      unwrapJson(
        await api.GET("/api/v1/contacts/{contact_id}", {
          params: { path: { contact_id: id } },
          headers: orgHeaders(orgId),
        }),
      ),
  });
}

/** The duplicates named by a 409 `possible_duplicate` response, or null for any other error. */
export function duplicatesFromError(err: unknown): ContactSummary[] | null {
  if (!(err instanceof ApiError) || err.status !== 409 || err.code !== "possible_duplicate") {
    return null;
  }
  const body = err.body as Partial<components["schemas"]["ContactDuplicateConflict"]> | undefined;
  return Array.isArray(body?.duplicates) ? body.duplicates : [];
}

export function useCreateContact() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: { values: ContactFormValues; confirmDuplicate: boolean }) =>
      unwrapJson(
        await api.POST("/api/v1/contacts", {
          body: { ...toContactPayload(input.values), confirm_duplicate: input.confirmDuplicate },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: contactKeys.all(orgId) });
    },
  });
}

export function useUpdateContact(contactId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (values: ContactFormValues) =>
      unwrapJson(
        await api.PATCH("/api/v1/contacts/{contact_id}", {
          params: { path: { contact_id: contactId } },
          body: toContactPayload(values),
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: contactKeys.all(orgId) });
    },
  });
}

export function useArchiveContact(contactId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      unwrap(
        await api.DELETE("/api/v1/contacts/{contact_id}", {
          params: { path: { contact_id: contactId } },
          headers: orgHeaders(orgId),
        }),
      );
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: contactKeys.all(orgId) });
    },
  });
}

const PICKER_LIMIT = 10;

/** Top matches for the picker: `GET /api/v1/contacts?q=…&limit=10`. */
export function contactSearchQuery(orgId: string, q: string) {
  return queryOptions({
    queryKey: [...contactKeys.all(orgId), "picker", q] as const,
    queryFn: async (): Promise<Contact[]> =>
      unwrapJson(
        await api.GET("/api/v1/contacts", {
          params: { query: { q, limit: PICKER_LIMIT } },
          headers: orgHeaders(orgId),
        }),
      ).items,
    staleTime: 30_000,
  });
}
