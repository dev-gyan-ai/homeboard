import { queryOptions, useMutation, useQuery } from "@tanstack/react-query";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { publicApi } from "./publicClient";

export type PublicLeadForm = components["schemas"]["PublicLeadFormOut"];
export type LeadFormSubmission = components["schemas"]["LeadFormSubmission"];
export type LeadFormSubmitResult = components["schemas"]["LeadFormSubmitResult"];

export const publicLeadFormKeys = {
  form: (publicKey: string) => ["public-lead-form", publicKey] as const,
};

/** `GET /api/v1/public/lead-forms/{public_key}`: only the company name. No retry: a 404 is final. */
export function publicLeadFormQuery(publicKey: string) {
  return queryOptions({
    queryKey: publicLeadFormKeys.form(publicKey),
    queryFn: async (): Promise<PublicLeadForm> =>
      unwrapJson(
        await publicApi.GET("/api/v1/public/lead-forms/{public_key}", {
          params: { path: { public_key: publicKey } },
        }),
      ),
    retry: false,
    staleTime: Infinity,
  });
}

export function usePublicLeadForm(publicKey: string) {
  return useQuery(publicLeadFormQuery(publicKey));
}

/** `POST /api/v1/public/lead-forms/{public_key}/submissions`. */
export function useSubmitLeadForm(publicKey: string) {
  return useMutation({
    mutationFn: async (body: LeadFormSubmission): Promise<LeadFormSubmitResult> =>
      unwrapJson(
        await publicApi.POST("/api/v1/public/lead-forms/{public_key}/submissions", {
          params: { path: { public_key: publicKey } },
          body,
        }),
      ),
  });
}
