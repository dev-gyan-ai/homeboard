import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { LeadEditPage } from "@/features/leads/LeadEditPage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/leads/$leadId/edit")({
  component: LeadEditRoute,
});

function LeadEditRoute() {
  const { leadId } = Route.useParams();
  return (
    <RequirePermission anyOf={[PERM.LEADS_MANAGE]}>
      <LeadEditPage leadId={leadId} />
    </RequirePermission>
  );
}
