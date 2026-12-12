import type { QueryClient } from "@tanstack/react-query";
import { setOnSessionExpired } from "@/api/client";
import type { createAppRouter } from "@/router";
import { meQuery } from "./meQuery";
import { setSignedInUserId } from "./signedInUser";

const AUTH_PATHS = ["/sign-in", "/sign-up", "/forgot-password", "/reset-password", "/verify-email"];

/**
 * When a refresh fails after a 401: forget the user and send them to sign in, returning to the
 * current page (path, search and hash) afterwards. Does nothing on the auth pages themselves.
 */
export function installSessionExpiredHandler(
  router: ReturnType<typeof createAppRouter>,
  queryClient: QueryClient,
): void {
  setOnSessionExpired(() => {
    setSignedInUserId(null);
    queryClient.setQueryData(meQuery.queryKey, null);
    const { pathname, href } = router.state.location;
    if (AUTH_PATHS.includes(pathname)) return;
    void router.navigate({ to: "/sign-in", search: { redirect: href }, replace: true });
  });
}
