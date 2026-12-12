import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { EmptyState } from "@/components/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ArchiveContactButton } from "./ArchiveContactButton";
import { ContactForm } from "./ContactForm";
import { EmailLink, PhoneLink } from "./ContactLinks";
import { contactQuery, useUpdateContact, type Contact } from "./queries";
import { CONTACT_TYPE_LABELS } from "./schemas";

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="break-words whitespace-pre-wrap">{children}</dd>
    </div>
  );
}

function ContactView({ contact }: { contact: Contact }) {
  const navigate = useNavigate();
  const update = useUpdateContact(contact.id);
  const [editing, setEditing] = useState(false);

  if (editing) {
    return (
      <ContactForm
        contact={contact}
        submitLabel="Save changes"
        onSubmit={(values) => update.mutateAsync(values)}
        onSaved={() => {
          toast.success("Contact saved.");
          setEditing(false);
        }}
        onCancel={() => {
          setEditing(false);
        }}
      />
    );
  }

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary">{CONTACT_TYPE_LABELS[contact.type]}</Badge>
        {contact.archived ? <Badge variant="outline">Archived</Badge> : null}
      </div>
      <dl className="flex flex-col gap-3">
        {contact.name && contact.company ? (
          <Detail label="Company">{contact.company}</Detail>
        ) : null}
        {contact.phone ? (
          <Detail label="Phone">
            <PhoneLink phone={contact.phone} />
          </Detail>
        ) : null}
        {contact.email ? (
          <Detail label="Email">
            <EmailLink email={contact.email} />
          </Detail>
        ) : null}
        {contact.trade ? <Detail label="Trade">{contact.trade}</Detail> : null}
        {contact.address ? <Detail label="Address">{contact.address}</Detail> : null}
        {contact.notes ? <Detail label="Notes">{contact.notes}</Detail> : null}
      </dl>
      {contact.archived ? (
        <p className="text-sm text-muted-foreground">
          This contact is archived. It no longer appears in your list.
        </p>
      ) : (
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button
            type="button"
            onClick={() => {
              setEditing(true);
            }}
          >
            Edit
          </Button>
          <ArchiveContactButton
            contactId={contact.id}
            displayName={contact.display_name}
            onArchived={() => {
              toast.success("Contact archived.");
              void navigate({ to: "/contacts" });
            }}
          />
        </div>
      )}
    </div>
  );
}

/** `/contacts/$contactId` (S1-002 AC4): details, edit mode, archive. */
export function ContactDetailPage({ contactId }: { contactId: string }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const query = useQuery({ ...contactQuery(orgId, contactId), retry: false });

  if (query.isPending) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading contact">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-24 w-full max-w-2xl" />
      </div>
    );
  }
  if (query.isError) {
    const notFound = query.error instanceof ApiError && query.error.status === 404;
    return (
      <div className="flex flex-col gap-4">
        <h1 className="text-2xl font-semibold">Contact</h1>
        {notFound ? (
          <EmptyState title="Contact not found">
            It may have been removed, or it belongs to another company.
          </EmptyState>
        ) : (
          <div role="alert" className="flex flex-col items-start gap-2">
            <p className="text-destructive">We couldn&apos;t load this contact.</p>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                void query.refetch();
              }}
            >
              Try again
            </Button>
          </div>
        )}
        <Link to="/contacts" className="inline-flex min-h-11 items-center text-primary underline">
          Back to contacts
        </Link>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <Link
        to="/contacts"
        className="inline-flex min-h-11 items-center self-start text-sm text-primary underline"
      >
        Back to contacts
      </Link>
      <h1 className="text-2xl font-semibold break-words">{query.data.display_name}</h1>
      <ContactView key={query.data.updated_at} contact={query.data} />
    </div>
  );
}
