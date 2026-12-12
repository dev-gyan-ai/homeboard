import type { QueryClient } from "@tanstack/react-query";
import { redirect } from "@tanstack/react-router";
import { ApiError } from "@/api/errors";
import { requireSignedIn } from "@/features/auth/guards";
import { meQuery, type Me } from "@/features/auth/meQuery";
import { getActiveOrgId, setActiveOrgId } from "./activeOrg";
import { currentOrgQuery, orgKeys, type CurrentOrg } from "./queries";

/**
 * Which organization to open: this tab's or the device's choice if it is still a membership,
 * else the server's default (last used), else the only membership. Null means "ask the user".
 */
export function pickActiveOrg(
  me: Pick<Me, "memberships" | "default_organization_id">,
): string | null {
  const ids = new Set(me.memberships.map((m) => m.organization_id));
  const stored = getActiveOrgId();
  if (stored && ids.has(stored)) return stored;
  if (me.default_organization_id && ids.has(me.default_organization_id)) {
    return me.default_organization_id;
  }
  const only = me.memberships.length === 1 ? me.memberships[0] : undefined;
  return only ? only.organization_id : null;
}

/**
 * The `_builder` guard: signed in, a member of at least one organization, and one picked.
 * A 404 for the picked organization (removed or deleted since) clears it, refetches /me and
 * re-runs once; a second 404 is a real error.
 */
export async function requireActiveOrg(
  queryClient: QueryClient,
  returnTo: string,
  attempt = 0,
): Promise<{ me: Me; orgId: string; current: CurrentOrg }> {
  const me = await requireSignedIn(queryClient, returnTo);
  if (me.memberships.length === 0) {
    throw redirect({ to: "/onboarding/company" });
  }
  const orgId = pickActiveOrg(me);
  if (!orgId) {
    throw redirect({ to: "/select-organization", search: { redirect: returnTo } });
  }
  setActiveOrgId(orgId);
  try {
    const current = await queryClient.query({ ...currentOrgQuery(orgId), staleTime: "static" });
    return { me, orgId, current };
  } catch (err) {
    if (!(err instanceof ApiError) || err.status !== 404) throw err;
    // Never keep sending a selector the server refuses.
    setActiveOrgId(null);
    queryClient.removeQueries({ queryKey: orgKeys.org(orgId) });
    if (attempt > 0) throw err;
    await queryClient.query({ ...meQuery, staleTime: 0 });
    return requireActiveOrg(queryClient, returnTo, attempt + 1);
  }
}
