import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import { meQuery } from "@/features/auth/meQuery";
import { setActiveOrgId } from "./activeOrg";
import type { Permission } from "./permissions";
import { hasAnyPermission } from "./perms";
import { currentOrgQuery, orgHeaders, orgKeys } from "./queries";
import { browserTimeZone } from "./timezones";

/** The active organization inside the builder app (the `_builder` guard has already loaded it). */
export function useCurrentOrg() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery(currentOrgQuery(orgId));
}

/**
 * The permissions the user's role holds in the active organization (undefined while loading or
 * on error). Use them to hide UI only: the server enforces every permission.
 */
export function usePermissions(): readonly string[] | undefined {
  return useCurrentOrg().data?.permissions;
}

/**
 * Whether the user's role in the active organization holds `perm`. Use it to hide UI only:
 * the server enforces every permission. False while loading or on error.
 */
export function usePermission(perm: Permission): boolean {
  return hasAnyPermission(usePermissions(), [perm]);
}

/** Whether the role holds at least one of `perms` (S1-001). False while loading or on error. */
export function useAnyPermission(...perms: Permission[]): boolean {
  return hasAnyPermission(usePermissions(), perms);
}

export function useCreateOrganization() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: { name: string }) => {
      // S1-001 AC10: the browser's IANA zone; the server stores America/New_York when it is
      // missing or unknown, so an odd browser never blocks creation.
      const timezone = browserTimeZone();
      return unwrapJson(
        await api.POST("/api/v1/organizations", {
          body: timezone ? { ...body, timezone } : body,
        }),
      );
    },
    onSuccess: async (org) => {
      setActiveOrgId(org.id);
      queryClient.removeQueries({ queryKey: orgKeys.all });
      // The guard reads memberships from /me: wait for the fresh list before navigating.
      await queryClient.query({ ...meQuery, staleTime: 0 });
    },
  });
}

/** Owner only (`org.manage`): change the organization's time zone (S1-001 AC11). */
export function useUpdateTimezone() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (timezone: string) =>
      unwrapJson(
        await api.PUT("/api/v1/organizations/current/timezone", {
          body: { timezone },
          headers: orgHeaders(orgId),
        }),
      ),
    onSuccess: (org) => {
      queryClient.setQueryData(orgKeys.current(orgId), org);
    },
  });
}

/**
 * The one switch routine (select screen and shell switcher): tell the server, remember it on this
 * device, then drop every tenant query so no screen shows the previous company's data.
 */
export function useSwitchOrganization() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (organizationId: string) => {
      unwrap(
        await api.POST("/api/v1/organizations/{organization_id}/activate", {
          params: { path: { organization_id: organizationId } },
        }),
      );
      return organizationId;
    },
    onSuccess: (organizationId) => {
      setActiveOrgId(organizationId);
      queryClient.removeQueries({ queryKey: orgKeys.all });
    },
  });
}
