import type { DragEvent } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRightLeftIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { formatMoney } from "@/lib/money";
import { leadTitleLinkClass, UnseenBadge } from "../LeadCard";
import { LEAD_STATUSES, LEAD_STATUS_LABELS, type LeadStatus } from "../options";
import type { LeadListItem } from "../queries";
import { LeadCardBadgeSlot } from "../slots/LeadCardBadgeSlot";

export const DRAG_TYPE = "application/x-lead-id";

/**
 * A lead on the board (S1-004 AC1, AC5): title, primary contact, value, confidence, salesperson,
 * the "New" marker and the S1-005 badge slot. "Move to" is the touch and keyboard way to change
 * the stage; on desktop the card can also be dragged (`draggable`).
 */
export function BoardCard({
  lead,
  draggable,
  onMove,
}: {
  lead: LeadListItem;
  draggable: boolean;
  onMove: (lead: LeadListItem, to: LeadStatus) => void;
}) {
  function onDragStart(event: DragEvent<HTMLLIElement>) {
    event.dataTransfer.setData(DRAG_TYPE, lead.id);
    event.dataTransfer.effectAllowed = "move";
  }

  return (
    <li
      data-lead-id={lead.id}
      {...(draggable ? { draggable: true, onDragStart } : {})}
      className="flex min-w-0 flex-col gap-1 rounded-xl border bg-card p-3 text-card-foreground"
    >
      <div className="flex min-w-0 items-start justify-between gap-2">
        <Link to="/leads/$leadId" params={{ leadId: lead.id }} className={leadTitleLinkClass}>
          {lead.title}
        </Link>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="outline"
              size="icon"
              className="size-11 shrink-0"
              aria-label={`Move ${lead.title} to another stage`}
            >
              <ArrowRightLeftIcon aria-hidden="true" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            {LEAD_STATUSES.filter((status) => status !== lead.status).map((status) => (
              <DropdownMenuItem
                key={status}
                onSelect={() => {
                  onMove(lead, status);
                }}
              >
                {`Move to ${LEAD_STATUS_LABELS[status]}`}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      <div className="flex flex-wrap items-center gap-1 empty:hidden">
        <UnseenBadge lead={lead} />
        <LeadCardBadgeSlot leadId={lead.id} />
      </div>
      <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
        {lead.primary_contact?.display_name ?? "No contact"}
      </p>
      <dl className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <div className="flex gap-1">
          <dt className="sr-only">Value</dt>
          <dd className="font-medium tabular-nums">
            {lead.estimated_value ? formatMoney(lead.estimated_value) : "No value"}
          </dd>
        </div>
        {lead.confidence !== null ? (
          <div className="flex gap-1">
            <dt className="text-muted-foreground">Confidence</dt>
            <dd className="tabular-nums">{`${String(lead.confidence)}%`}</dd>
          </div>
        ) : null}
      </dl>
      <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
        {lead.salesperson ? lead.salesperson.display_name : "No salesperson"}
      </p>
    </li>
  );
}
