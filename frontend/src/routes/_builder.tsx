import { createFileRoute, Outlet } from "@tanstack/react-router";
import { BuilderShell } from "@/components/layout/BuilderShell";
import { requireActiveOrg } from "@/features/orgs/guard";

// Signed in, a member of an organization, and one picked (S0-007). Tenant query keys start
// with ["org", orgId, ...]; the guard puts orgId in the route context.
export const Route = createFileRoute("/_builder")({
  beforeLoad: ({ context, location }) => requireActiveOrg(context.queryClient, location.href),
  component: () => (
    <BuilderShell>
      <Outlet />
    </BuilderShell>
  ),
});
