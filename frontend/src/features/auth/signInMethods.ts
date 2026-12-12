import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { meQuery } from "./meQuery";

export type SignInMethods = components["schemas"]["SignInMethodsResponse"];
export type Identity = components["schemas"]["IdentityOut"];

/** The signed-in user's password flag and linked identities (person-level, not organization data). */
export const signInMethodsQuery = queryOptions({
  queryKey: ["auth", "sign-in-methods"] as const,
  queryFn: async (): Promise<SignInMethods> =>
    unwrapJson(await api.GET("/api/v1/auth/sign-in-methods")),
  staleTime: 0,
});

function useRefreshMethods() {
  const queryClient = useQueryClient();
  // /me carries `has_password` too, so both are refreshed after any change (or failure that
  // shows the cache was stale).
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: signInMethodsQuery.queryKey }),
      queryClient.invalidateQueries({ queryKey: meQuery.queryKey }),
    ]);
}

export function useUnlinkIdentity() {
  const refresh = useRefreshMethods();
  return useMutation({
    mutationFn: async (identityId: string) => {
      unwrap(
        await api.DELETE("/api/v1/auth/identities/{identity_id}", {
          params: { path: { identity_id: identityId } },
        }),
      );
    },
    onSettled: refresh,
  });
}

export function useSetPassword() {
  const refresh = useRefreshMethods();
  return useMutation({
    mutationFn: async (body: { current_password?: string; new_password: string }) => {
      unwrap(await api.PUT("/api/v1/auth/password", { body }));
    },
    onSuccess: refresh,
  });
}

export function useRemovePassword() {
  const refresh = useRefreshMethods();
  return useMutation({
    mutationFn: async () => {
      unwrap(await api.DELETE("/api/v1/auth/password"));
    },
    onSettled: refresh,
  });
}
