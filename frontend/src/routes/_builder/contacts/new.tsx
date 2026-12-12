import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { NewContactPage } from "@/features/contacts/NewContactPage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/contacts/new")({
  component: () => (
    <RequirePermission anyOf={[PERM.CONTACTS_MANAGE]}>
      <NewContactPage />
    </RequirePermission>
  ),
});
