import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { LeadFormSettingsPage } from "@/features/leads/form-settings/LeadFormSettingsPage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/leads/website-form")({
  component: () => (
    <RequirePermission anyOf={[PERM.LEADS_MANAGE]}>
      <LeadFormSettingsPage />
    </RequirePermission>
  ),
});
