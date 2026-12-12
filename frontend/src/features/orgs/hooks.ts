import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { api } from "@/api/client";
import { unwrap, unwrapJson } from "@/api/errors";
import { meQuery } from "@/features/auth/meQuery";
import { setActiveOrgId } from "./activeOrg";
import type { Permission } from "./permissions";
import { currentOrgQuery, orgKeys } from "./queries";

/** The active organization inside the builder app (the `_builder` guard has already loaded it). */
export function useCurrentOrg() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  return useQuery(currentOrgQuery(orgId));
}

/**
 * Whether the user's role in the active organization holds `perm`. Use it to hide UI only:
 * the server enforces every permission. False while loading or on error.
 */
export function usePermission(perm: Permission): boolean {
  const { data } = useCurrentOrg();
  return data?.permissions.includes(perm) ?? false;
}

export function useCreateOrganization() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: { name: string }) =>
      unwrapJson(await api.POST("/api/v1/organizations", { body })),
    onSuccess: async (org) => {
      setActiveOrgId(org.id);
      queryClient.removeQueries({ queryKey: orgKeys.all });
      // The guard reads memberships from /me: wait for the fresh list before navigating.
      await queryClient.query({ ...meQuery, staleTime: 0 });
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
