import { queryOptions } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";

export type Me = components["schemas"]["MeResponse"];

/** The current user, or null when anonymous (a 401 is an answer, not an error). */
export const meQuery = queryOptions({
  queryKey: ["auth", "me"] as const,
  queryFn: async (): Promise<Me | null> => {
    const result = await api.GET("/api/v1/auth/me");
    if (result.response.status === 401) return null;
    return unwrapJson(result);
  },
  retry: false,
});
