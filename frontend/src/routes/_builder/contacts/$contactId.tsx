import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { ContactDetailPage } from "@/features/contacts/ContactDetailPage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/contacts/$contactId")({
  component: ContactDetailRoute,
});

function ContactDetailRoute() {
  const { contactId } = Route.useParams();
  return (
    <RequirePermission anyOf={[PERM.CONTACTS_MANAGE]}>
      <ContactDetailPage contactId={contactId} />
    </RequirePermission>
  );
}
