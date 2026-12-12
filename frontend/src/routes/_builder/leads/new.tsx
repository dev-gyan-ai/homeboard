import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { LeadCreatePage } from "@/features/leads/LeadCreatePage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/leads/new")({
  component: () => (
    <RequirePermission anyOf={[PERM.LEADS_MANAGE]}>
      <LeadCreatePage />
    </RequirePermission>
  ),
});
