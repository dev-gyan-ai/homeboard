import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { LeadDetail } from "@/features/leads/LeadDetail";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/leads/$leadId/")({
  component: LeadDetailRoute,
});

function LeadDetailRoute() {
  const { leadId } = Route.useParams();
  return (
    <RequirePermission anyOf={[PERM.LEADS_MANAGE]}>
      <LeadDetail leadId={leadId} />
    </RequirePermission>
  );
}
