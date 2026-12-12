import type { QueryClient } from "@tanstack/react-query";
import { redirect } from "@tanstack/react-router";
import { meQuery } from "./meQuery";
import { safeRedirect } from "./redirect";

/** For builder routes: anonymous visitors go to sign-in and come back afterwards. */
export async function requireSignedIn(queryClient: QueryClient, returnTo: string) {
  const me = await queryClient.query({ ...meQuery, staleTime: "static" });
  // TanStack Router redirects are thrown by design (not Error instances).
  // eslint-disable-next-line @typescript-eslint/only-throw-error
  if (!me) throw redirect({ to: "/sign-in", search: { redirect: returnTo } });
  return me;
}

/** For sign-in and sign-up: a signed-in visitor is sent on to where they were headed. */
export async function redirectIfSignedIn(queryClient: QueryClient, redirectTo: string | undefined) {
  const me = await queryClient.query({ ...meQuery, staleTime: "static" });
  // eslint-disable-next-line @typescript-eslint/only-throw-error
  if (me) throw redirect({ href: safeRedirect(redirectTo) });
}
