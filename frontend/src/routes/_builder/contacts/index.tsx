import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { ContactsPage } from "@/features/contacts/ContactsPage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/contacts/")({
  component: () => (
    <RequirePermission anyOf={[PERM.CONTACTS_MANAGE]}>
      <ContactsPage />
    </RequirePermission>
  ),
});
