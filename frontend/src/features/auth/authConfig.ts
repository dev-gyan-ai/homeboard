import { queryOptions } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";

export type AuthConfig = components["schemas"]["AuthConfigResponse"];

/** Which sign-in options this deployment offers (social providers, the local dev shortcut). */
export const authConfigQuery = queryOptions({
  queryKey: ["auth", "config"] as const,
  queryFn: async (): Promise<AuthConfig> => unwrapJson(await api.GET("/api/v1/auth/config")),
  staleTime: 5 * 60 * 1000,
  retry: false,
});
