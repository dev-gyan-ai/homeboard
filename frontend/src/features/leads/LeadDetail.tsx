import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { ApiError, errorDetails } from "@/api/errors";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { EmailLink, PhoneLink } from "@/features/contacts/ContactLinks";
import { useCurrentOrg, usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { formatMoney } from "@/lib/money";
import { ArchiveLeadButton } from "./ArchiveLeadButton";
import { formatCalendarDate, formatTimestamp } from "./format";
import { SpamBadge, UnseenBadge } from "./LeadCard";
import { selectClass } from "./LeadFilters";
import { LeadLoadError } from "./LeadLoadError";
import { LostReasonDialog } from "./LostReasonDialog";
import { NotSpamButton } from "./NotSpamButton";
import {
  LEAD_SOURCE_LABELS,
  LEAD_STATUSES,
  LEAD_STATUS_LABELS,
  PROJECT_TYPE_LABELS,
  type LeadStatus,
} from "./options";
import {
  leadQuery,
  useAcknowledgeLead,
  useChangeLeadStatus,
  type Lead,
  type LeadContact,
} from "./queries";
import { CONTROL_CHARS_MESSAGE } from "./schemas";
import { LeadEstimatesSlot } from "@/features/estimates/owner/LeadEstimatesSlot";
import { LeadFollowUpSlot } from "./slots/LeadFollowUpSlot";
import { LeadTimelineSlot } from "./slots/LeadTimelineSlot";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="whitespace-pre-wrap [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/** Who created or last changed the lead; null means the public website form (no user). */
function byWhom(person: Lead["created_by"], origin: Lead["origin"]): string {
  if (person) return person.display_name;
  return origin === "public_form" ? "the website form" : "a former teammate";
}

function statusErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 422) {
    const onReason = errorDetails(err).find((d) => d.field === "body.lost_reason");
    if (onReason) {
      return onReason.code === "text_invalid"
        ? CONTROL_CHARS_MESSAGE
        : "The reason can be at most 500 characters.";
    }
  }
  if (err instanceof ApiError && err.status === 404) {
    return "This lead is no longer available. It may have been archived.";
  }
  return "We couldn't change the status. Please try again.";
}

/** Status as a native select (S1-003 AC5); Lost asks for an optional reason first. */
function StatusControl({ lead }: { lead: Lead }) {
  const id = useId();
  const change = useChangeLeadStatus(lead.id);
  const [lostOpen, setLostOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dialogError, setDialogError] = useState<string | null>(null);

  async function move(status: LeadStatus, lostReason: string | null) {
    try {
      await change.mutateAsync({ status, lostReason });
      return true;
    } catch (err) {
      const message = statusErrorMessage(err);
      if (status === "lost") setDialogError(message);
      else setError(message);
      return false;
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-2 sm:w-64">
      <label htmlFor={`${id}-status`} className="text-sm font-medium">
        Status
      </label>
      <select
        id={`${id}-status`}
        className={selectClass}
        value={lead.status}
        disabled={change.isPending}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => {
          const next = LEAD_STATUSES.find((s) => s === e.target.value);
          if (!next || next === lead.status) return;
          setError(null);
          if (next === "lost") {
            setDialogError(null);
            setLostOpen(true);
            return;
          }
          void move(next, null).then((ok) => {
            if (ok) toast.success(`Moved to ${LEAD_STATUS_LABELS[next]}.`);
          });
        }}
      >
        {LEAD_STATUSES.map((status) => (
          <option key={status} value={status}>
            {LEAD_STATUS_LABELS[status]}
          </option>
        ))}
      </select>
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <LostReasonDialog
        open={lostOpen}
        saving={change.isPending}
        error={dialogError}
        onCancel={() => {
          setLostOpen(false);
        }}
        onConfirm={(reason) => {
          void move("lost", reason).then((ok) => {
            if (!ok) return;
            setLostOpen(false);
            toast.success("Moved to Lost.");
          });
        }}
      />
    </div>
  );
}

function ContactItem({ contact, canOpen }: { contact: LeadContact; canOpen: boolean }) {
  return (
    <li className="flex min-w-0 flex-col rounded-xl border p-3">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {canOpen ? (
          <Link
            to="/contacts/$contactId"
            params={{ contactId: contact.contact_id }}
            className="inline-flex min-h-11 max-w-full items-center font-medium [overflow-wrap:anywhere] underline-offset-4 hover:underline"
          >
            {contact.display_name}
          </Link>
        ) : (
          <span className="font-medium [overflow-wrap:anywhere]">{contact.display_name}</span>
        )}
        {contact.is_primary ? <Badge>Primary</Badge> : null}
        {contact.archived ? <Badge variant="outline">Archived</Badge> : null}
      </div>
      {contact.phone ? <PhoneLink phone={contact.phone} className="self-start" /> : null}
      {contact.email ? <EmailLink email={contact.email} className="self-start" /> : null}
    </li>
  );
}

function LeadView({ lead }: { lead: Lead }) {
  const navigate = useNavigate();
  const timeZone = useCurrentOrg().data?.timezone;
  const canOpenContacts = usePermission(PERM.CONTACTS_MANAGE);
  const acknowledge = useAcknowledgeLead(lead.id);
  const acknowledged = useRef(new Set<string>());

  // Opening an unseen lead marks it seen (S1-004 AC5, S1-006 AC9). Once per lead per visit.
  const { mutate: markSeen } = acknowledge;
  useEffect(() => {
    if (!lead.is_unseen || acknowledged.current.has(lead.id)) return;
    acknowledged.current.add(lead.id);
    markSeen();
  }, [lead.id, lead.is_unseen, markSeen]);

  return (
    <div className="flex max-w-3xl min-w-0 flex-col gap-6">
      <div className="flex min-w-0 flex-col gap-4">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <h1 className="min-w-0 text-2xl font-semibold [overflow-wrap:anywhere]">{lead.title}</h1>
          <UnseenBadge lead={lead} />
          <SpamBadge lead={lead} />
        </div>
        {lead.possible_spam ? <NotSpamButton leadId={lead.id} title={lead.title} /> : null}
        <StatusControl lead={lead} />
        <LeadFollowUpSlot lead={lead} />
      </div>

      <dl className="grid min-w-0 gap-4 sm:grid-cols-2">
        <Field label="Estimated value">
          {lead.estimated_value ? formatMoney(lead.estimated_value) : "Not set"}
        </Field>
        <Field label="Confidence">
          {lead.confidence !== null ? `${String(lead.confidence)}%` : "Not set"}
        </Field>
        <Field label="Projected sale date">
          {lead.projected_sale_date ? formatCalendarDate(lead.projected_sale_date) : "Not set"}
        </Field>
        <Field label="Salesperson">{lead.salesperson?.display_name ?? "No salesperson"}</Field>
        <Field label="Source">{lead.source ? LEAD_SOURCE_LABELS[lead.source] : "Not set"}</Field>
        <Field label="Project type">
          {lead.project_type ? PROJECT_TYPE_LABELS[lead.project_type] : "Not set"}
        </Field>
        <Field label="Address">{lead.address ?? "Not set"}</Field>
        {lead.status === "lost" ? (
          <Field label="Lost reason">{lead.lost_reason ?? "No reason given"}</Field>
        ) : null}
        {lead.notes ? (
          <div className="sm:col-span-2">
            <Field label="Notes">{lead.notes}</Field>
          </div>
        ) : null}
      </dl>

      <section aria-labelledby={`contacts-${lead.id}`} className="flex min-w-0 flex-col gap-3">
        <h2 id={`contacts-${lead.id}`} className="text-lg font-semibold">
          Contacts
        </h2>
        <ul className="flex flex-col gap-2">
          {lead.contacts.map((contact) => (
            <ContactItem key={contact.contact_id} contact={contact} canOpen={canOpenContacts} />
          ))}
        </ul>
      </section>

      <div className="flex flex-col gap-1 text-sm text-muted-foreground">
        <p>
          {`Created by ${byWhom(lead.created_by, lead.origin)}, ${formatTimestamp(lead.created_at, timeZone)}`}
        </p>
        <p>
          {`Updated by ${byWhom(lead.updated_by, lead.origin)}, ${formatTimestamp(lead.updated_at, timeZone)}`}
        </p>
      </div>

      <div className="flex flex-col gap-2 sm:flex-row">
        <Button asChild>
          <Link to="/leads/$leadId/edit" params={{ leadId: lead.id }}>
            Edit
          </Link>
        </Button>
        <ArchiveLeadButton
          leadId={lead.id}
          title={lead.title}
          onArchived={() => {
            toast.success("Lead archived.");
            void navigate({ to: "/leads" });
          }}
        />
      </div>

      <LeadEstimatesSlot leadId={lead.id} />
      <LeadTimelineSlot leadId={lead.id} />
    </div>
  );
}

/**
 * `/leads/$leadId` (S1-003 AC5 to AC7): header with status, follow-up slot (S1-005), fields,
 * contacts, who and when, Edit and Archive, then the timeline slot (S1-005) as the last section.
 */
export function LeadDetail({ leadId }: { leadId: string }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const query = useQuery({ ...leadQuery(orgId, leadId), retry: false });

  if (query.isPending) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading lead">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-11 w-64" />
        <Skeleton className="h-40 w-full max-w-3xl" />
      </div>
    );
  }
  if (query.isError) {
    return (
      <LeadLoadError
        error={query.error}
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Link
        to="/leads"
        className="inline-flex min-h-11 items-center self-start text-sm text-primary underline"
      >
        Back to leads
      </Link>
      <LeadView lead={query.data} />
    </div>
  );
}
