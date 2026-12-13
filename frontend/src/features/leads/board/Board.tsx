import { useEffect, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { TargetIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { DESKTOP_QUERY, useMediaQuery } from "@/lib/useMediaQuery";
import { cn } from "@/lib/utils";
import { LostReasonDialog } from "../LostReasonDialog";
import { LEAD_STATUSES, LEAD_STATUS_LABELS, type LeadStatus } from "../options";
import type { LeadListItem } from "../queries";
import type { BoardFilters } from "./boardQueries";
import { BoardColumn } from "./BoardColumn";
import { useBoard } from "./useBoard";
import { useMoveLead, usePendingColumns } from "./useMoveLead";

/**
 * The six columns (S1-004 AC1, AC3, AC10, AC11). From `md` up the columns sit side by side
 * inside a box that scrolls sideways on its own and cards can be dragged; below `md` a stage
 * selector shows one full-width column at a time and "Move to" is the way to move a card.
 */
export function Board({ filters, enabled }: { filters: BoardFilters; enabled: boolean }) {
  const desktop = useMediaQuery(DESKTOP_QUERY);
  const board = useBoard(filters, enabled);
  const move = useMoveLead();
  const pending = usePendingColumns();
  const [stage, setStage] = useState<LeadStatus>("new");
  const [lostFor, setLostFor] = useState<LeadListItem | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const focusLead = useRef<string | null>(null);

  // A moved card remounts in its new column, so keyboard focus would fall to <body>; put it back
  // on the card's Move button as soon as the card is on the board again (A6).
  useEffect(() => {
    const id = focusLead.current;
    if (!id) return;
    const trigger = [...(root.current?.querySelectorAll("[data-lead-id]") ?? [])]
      .find((el) => el.getAttribute("data-lead-id") === id)
      ?.querySelector("button");
    if (trigger instanceof HTMLElement) {
      trigger.focus();
      focusLead.current = null;
    }
  });

  function requestMove(lead: LeadListItem, to: LeadStatus, keepFocus = true) {
    if (to === lead.status) return;
    if (keepFocus) focusLead.current = lead.id;
    if (to === "lost") {
      setLostFor(lead);
      return;
    }
    move.mutate({ lead, to });
  }

  function dropLead(leadId: string, to: LeadStatus) {
    for (const column of board.columns) {
      const lead = column.page?.items.find((item) => item.id === leadId);
      if (lead) {
        requestMove(lead, to, false);
        return;
      }
    }
  }

  const noFilters = !filters.salespersonId && !filters.source && !filters.projectType;
  const loaded = board.columns.every((c) => c.page !== undefined);
  if (loaded && noFilters && board.columns.every((c) => (c.page?.total_count ?? 0) === 0)) {
    return (
      <EmptyState
        icon={TargetIcon}
        title="No leads yet"
        action={
          <Button asChild>
            <Link to="/leads/new">Add your first lead</Link>
          </Button>
        }
      >
        Record every prospect here so none gets lost in texts and spreadsheets.
      </EmptyState>
    );
  }

  const shown = desktop ? board.columns : board.columns.filter((c) => c.status === stage);

  return (
    <div ref={root} className="flex min-w-0 flex-col gap-3">
      {desktop ? null : (
        <div role="group" aria-label="Stage" className="-mx-1 flex gap-2 overflow-x-auto px-1">
          {LEAD_STATUSES.map((status) => {
            const count = board.columns.find((c) => c.status === status)?.page?.total_count;
            return (
              <button
                key={status}
                type="button"
                aria-pressed={stage === status}
                className={cn(
                  "min-h-11 shrink-0 rounded-md border px-3 text-sm font-medium whitespace-nowrap focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none",
                  stage === status
                    ? "border-primary bg-primary text-primary-foreground"
                    : "bg-background",
                )}
                onClick={() => {
                  setStage(status);
                }}
              >
                {count === undefined
                  ? LEAD_STATUS_LABELS[status]
                  : `${LEAD_STATUS_LABELS[status]} (${String(count)})`}
              </button>
            );
          })}
        </div>
      )}
      <div
        className={cn(
          "flex min-w-0 gap-3",
          desktop ? "items-start overflow-x-auto pb-2" : "flex-col",
        )}
      >
        {shown.map((column) => (
          <BoardColumn
            key={column.status}
            status={column.status}
            page={column.page}
            loading={column.isPending && enabled}
            failed={column.isError}
            pending={pending.has(column.status)}
            filters={filters}
            draggable={desktop}
            onMove={requestMove}
            onDropLead={dropLead}
            onRetry={() => {
              void board.refetch();
            }}
          />
        ))}
      </div>
      <LostReasonDialog
        key={lostFor?.id ?? "none"}
        open={lostFor !== null}
        saving={false}
        error={null}
        onCancel={() => {
          setLostFor(null);
        }}
        onConfirm={(reason) => {
          if (lostFor) move.mutate({ lead: lostFor, to: "lost", lostReason: reason });
          setLostFor(null);
        }}
      />
    </div>
  );
}
