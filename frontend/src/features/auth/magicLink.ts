import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import type { components } from "@/api/schema";
import { setActiveOrgId } from "@/features/orgs/activeOrg";
import { meQuery, type Me } from "./meQuery";
import { safeRedirect } from "./redirect";
import { getStoredUserId, setSignedInUserId } from "./signedInUser";

export type DevLoginUser = components["schemas"]["DevLoginUser"];

/**
 * Makes `me` the signed-in user in this tab. The magic-link page is open to a visitor who is
 * already signed in, so when the account changes nothing cached for the previous user (company
 * data, the picked company) may survive.
 */
export function adoptSession(queryClient: QueryClient, me: Me): void {
  // `me` is often not loaded on the magic-link page, so the device's stored user is the main check.
  const knownIds = [queryClient.getQueryData(meQuery.queryKey)?.user.id, getStoredUserId()];
  if (knownIds.some((id) => id && id !== me.user.id)) {
    setActiveOrgId(null);
    queryClient.removeQueries();
  }
  setSignedInUserId(me.user.id);
  queryClient.setQueryData(meQuery.queryKey, me);
}

/** POST /auth/magic-link: the same 202 whether or not the address has an account. */
export function useRequestMagicLink() {
  return useMutation({
    mutationFn: async (body: { email: string; redirect?: string | undefined }) => {
      const redirect = body.redirect === undefined ? undefined : safeRedirect(body.redirect);
      unwrap(
        await api.POST("/api/v1/auth/magic-link", {
          body: { email: body.email, ...(redirect ? { redirect } : {}) },
        }),
      );
    },
  });
}

/** POST /auth/magic-link/consume: signs in and returns the server-checked redirect. */
export function useConsumeMagicLink() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (token: string) =>
      unwrapJson(await api.POST("/api/v1/auth/magic-link/consume", { body: { token } })),
    onSuccess: (data) => {
      adoptSession(queryClient, data.me);
    },
  });
}

/** The seeded users offered by the local "Log in as…" shortcut. */
export function useDevLoginUsers(enabled: boolean) {
  return useQuery({
    queryKey: ["auth", "dev-login", "users"] as const,
    queryFn: async (): Promise<DevLoginUser[]> =>
      unwrapJson(await api.GET("/api/v1/auth/dev-login/users")),
    enabled,
    retry: false,
  });
}

export function useDevLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (userId: string) =>
      unwrapJson(await api.POST("/api/v1/auth/dev-login", { body: { user_id: userId } })),
    onSuccess: (me) => {
      adoptSession(queryClient, me);
    },
  });
}
