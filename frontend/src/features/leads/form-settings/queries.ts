import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { orgHeaders } from "@/features/orgs/queries";
import { leadKeys } from "../queries";

export type LeadFormSettings = components["schemas"]["LeadFormOut"];

export const leadFormKeys = {
  all: (orgId: string) => [...leadKeys.all(orgId), "lead-forms"] as const,
};

/** `GET /api/v1/lead-forms`: always one item (the API creates the form on first use). */
export function leadFormsQuery(orgId: string) {
  return queryOptions({
    queryKey: leadFormKeys.all(orgId),
    queryFn: async (): Promise<LeadFormSettings> => {
      const forms = unwrapJson(await api.GET("/api/v1/lead-forms", { headers: orgHeaders(orgId) }));
      const form = forms[0];
      if (!form) throw new Error("The lead form is missing.");
      return form;
    },
  });
}

export function useUpdateLeadForm(formId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (enabled: boolean): Promise<LeadFormSettings> =>
      unwrapJson(
        await api.PATCH("/api/v1/lead-forms/{lead_form_id}", {
          params: { path: { lead_form_id: formId } },
          body: { enabled },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: (form) => {
      queryClient.setQueryData(leadFormKeys.all(orgId), form);
    },
  });
}

export function useRotateLeadFormKey(formId: string) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<LeadFormSettings> =>
      unwrapJson(
        await api.POST("/api/v1/lead-forms/{lead_form_id}/rotate-key", {
          params: { path: { lead_form_id: formId } },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: (form) => {
      queryClient.setQueryData(leadFormKeys.all(orgId), form);
    },
  });
}
