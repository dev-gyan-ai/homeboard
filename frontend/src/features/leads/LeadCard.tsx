import { Link } from "@tanstack/react-router";
import { Badge } from "@/components/ui/badge";
import { formatMoney } from "@/lib/money";
import { formatCalendarDate } from "./format";
import { NotSpamButton } from "./NotSpamButton";
import { LEAD_STATUS_LABELS, PROJECT_TYPE_LABELS } from "./options";
import type { LeadListItem } from "./queries";
import { LeadCardBadgeSlot } from "./slots/LeadCardBadgeSlot";

export const leadTitleLinkClass =
  "inline-flex min-h-11 max-w-full min-w-0 items-center font-medium [overflow-wrap:anywhere] underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

/** Shown when a lead was created by the public form and nobody has opened or moved it yet. */
export function UnseenBadge({ lead }: { lead: Pick<LeadListItem, "is_unseen" | "status"> }) {
  return lead.is_unseen && lead.status === "new" ? <Badge>New</Badge> : null;
}

/** Shown on a lead the public form kept as possible spam (honeypot tripped; Owners and PMs only). */
export function SpamBadge({ lead }: { lead: Pick<LeadListItem, "possible_spam"> }) {
  return lead.possible_spam ? <Badge variant="destructive">Possible spam</Badge> : null;
}

/** A lead in the phone layout of the list (S1-003 AC11). */
export function LeadCard({ lead }: { lead: LeadListItem }) {
  const facts = [
    lead.primary_contact?.display_name && lead.primary_contact.display_name !== lead.title
      ? lead.primary_contact.display_name
      : null,
    lead.project_type ? PROJECT_TYPE_LABELS[lead.project_type] : null,
    lead.salesperson ? `Salesperson: ${lead.salesperson.display_name}` : null,
  ].filter((v): v is string => v !== null);

  return (
    <li className="flex min-w-0 flex-col gap-1 rounded-xl border p-3">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <Link to="/leads/$leadId" params={{ leadId: lead.id }} className={leadTitleLinkClass}>
          {lead.title}
        </Link>
        <div className="flex flex-wrap items-center gap-1">
          <UnseenBadge lead={lead} />
          <SpamBadge lead={lead} />
          <Badge variant="secondary">{LEAD_STATUS_LABELS[lead.status]}</Badge>
          <LeadCardBadgeSlot leadId={lead.id} />
        </div>
      </div>
      {lead.possible_spam ? <NotSpamButton leadId={lead.id} title={lead.title} /> : null}
      {facts.map((fact) => (
        <p key={fact} className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
          {fact}
        </p>
      ))}
      <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <div className="flex gap-1">
          <dt className="text-muted-foreground">Value</dt>
          <dd className="font-medium tabular-nums">
            {lead.estimated_value ? formatMoney(lead.estimated_value) : "—"}
          </dd>
        </div>
        {lead.confidence !== null ? (
          <div className="flex gap-1">
            <dt className="text-muted-foreground">Confidence</dt>
            <dd className="tabular-nums">{`${String(lead.confidence)}%`}</dd>
          </div>
        ) : null}
        {lead.projected_sale_date ? (
          <div className="flex gap-1">
            <dt className="text-muted-foreground">Sale date</dt>
            <dd>{formatCalendarDate(lead.projected_sale_date)}</dd>
          </div>
        ) : null}
      </dl>
    </li>
  );
}
