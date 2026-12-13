import { Link } from "@tanstack/react-router";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatMoney } from "@/lib/money";
import { formatCalendarDate } from "./format";
import { LeadCard, SpamBadge, UnseenBadge, leadTitleLinkClass } from "./LeadCard";
import { NotSpamButton } from "./NotSpamButton";
import { LEAD_STATUS_LABELS } from "./options";
import type { LeadListItem, LeadPage } from "./queries";
import { LeadCardBadgeSlot } from "./slots/LeadCardBadgeSlot";

/**
 * The lead list (S1-003 AC4, AC11): cards below `md`, a table from `md` up, and a footer with the
 * count and the open pipeline of **all** leads matching the filters (from the API, never summed
 * here).
 */
export function LeadList({
  leads,
  totals,
}: {
  leads: LeadListItem[];
  totals: Pick<LeadPage, "total_count" | "open_estimated_value_total">;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <ul aria-label="Leads" className="flex flex-col gap-3 md:hidden">
        {leads.map((lead) => (
          <LeadCard key={lead.id} lead={lead} />
        ))}
      </ul>
      <div className="hidden md:block">
        <Table aria-label="Leads table">
          <TableHeader>
            <TableRow>
              <TableHead>Lead</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Contact</TableHead>
              <TableHead className="text-right">Estimated value</TableHead>
              <TableHead className="text-right">Confidence</TableHead>
              <TableHead>Sale date</TableHead>
              <TableHead>Salesperson</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {leads.map((lead) => (
              <TableRow key={lead.id}>
                <TableCell className="max-w-64 whitespace-normal">
                  <div className="flex flex-wrap items-center gap-1">
                    <Link
                      to="/leads/$leadId"
                      params={{ leadId: lead.id }}
                      className={leadTitleLinkClass}
                    >
                      {lead.title}
                    </Link>
                    <UnseenBadge lead={lead} />
                    <SpamBadge lead={lead} />
                    <LeadCardBadgeSlot leadId={lead.id} />
                  </div>
                  {lead.possible_spam ? (
                    <NotSpamButton leadId={lead.id} title={lead.title} />
                  ) : null}
                </TableCell>
                <TableCell>
                  <Badge variant="secondary">{LEAD_STATUS_LABELS[lead.status]}</Badge>
                </TableCell>
                <TableCell className="max-w-48 whitespace-normal [overflow-wrap:anywhere]">
                  {lead.primary_contact?.display_name ?? ""}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {lead.estimated_value ? formatMoney(lead.estimated_value) : ""}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {lead.confidence !== null ? `${String(lead.confidence)}%` : ""}
                </TableCell>
                <TableCell>
                  {lead.projected_sale_date ? formatCalendarDate(lead.projected_sale_date) : ""}
                </TableCell>
                <TableCell className="max-w-40 whitespace-normal [overflow-wrap:anywhere]">
                  {lead.salesperson?.display_name ?? ""}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <p
        className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-t pt-3 text-sm"
        aria-live="polite"
      >
        <span>{totals.total_count === 1 ? "1 lead" : `${String(totals.total_count)} leads`}</span>
        <span className="font-medium">
          {`Open pipeline: ${formatMoney(totals.open_estimated_value_total)}`}
        </span>
      </p>
    </div>
  );
}
