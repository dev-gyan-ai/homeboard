import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { FollowUpsDuePage } from "@/features/leads/activity/FollowUpsDuePage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/leads/follow-ups")({
  component: () => (
    <RequirePermission anyOf={[PERM.LEADS_MANAGE]}>
      <FollowUpsDuePage />
    </RequirePermission>
  ),
});
