import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { LeadsPage } from "@/features/leads/LeadsPage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/leads/")({
  component: () => (
    <RequirePermission anyOf={[PERM.LEADS_MANAGE]}>
      <LeadsPage />
    </RequirePermission>
  ),
});
