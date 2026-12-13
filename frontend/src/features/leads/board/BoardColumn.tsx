import { useState, type DragEvent } from "react";
import { Link } from "@tanstack/react-router";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";
import { LEAD_STATUS_LABELS, type LeadStatus } from "../options";
import type { LeadListItem, LeadPage } from "../queries";
import type { BoardFilters } from "./boardQueries";
import { BoardCard, DRAG_TYPE } from "./BoardCard";

/**
 * One stage of the board (S1-004 AC1, AC2, AC7, AC11): count and exact total in the header (the
 * server's strings, never summed here), the cards newest first, "No leads here" when empty, and
 * a drop target on desktop. `pending` greys the count and total while a move is being saved.
 */
export function BoardColumn({
  status,
  page,
  loading,
  failed,
  pending,
  filters,
  draggable,
  onMove,
  onDropLead,
  onRetry,
}: {
  status: LeadStatus;
  page: LeadPage | undefined;
  loading: boolean;
  failed: boolean;
  pending: boolean;
  filters: BoardFilters;
  draggable: boolean;
  onMove: (lead: LeadListItem, to: LeadStatus) => void;
  onDropLead: (leadId: string, to: LeadStatus) => void;
  onRetry: () => void;
}) {
  const [over, setOver] = useState(false);
  const label = LEAD_STATUS_LABELS[status];
  const closed = status === "won" || status === "lost";
  const items = page?.items ?? [];
  const total = page?.total_count ?? 0;
  const showAll = page !== undefined && (closed ? total > 0 : total > items.length);

  function hasLead(event: DragEvent) {
    return event.dataTransfer.types.includes(DRAG_TYPE);
  }

  const dropProps = draggable
    ? {
        onDragOver: (event: DragEvent) => {
          if (!hasLead(event)) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
          setOver(true);
        },
        onDragLeave: () => {
          setOver(false);
        },
        onDrop: (event: DragEvent) => {
          setOver(false);
          const id = event.dataTransfer.getData(DRAG_TYPE);
          if (!id) return;
          event.preventDefault();
          onDropLead(id, status);
        },
      }
    : {};

  return (
    <section
      aria-label={label}
      aria-busy={pending || loading}
      data-drop-over={over ? "true" : undefined}
      className={cn(
        "flex min-w-0 flex-col gap-3 rounded-xl border bg-muted/40 p-3",
        draggable && "w-72 shrink-0",
        over && "ring-2 ring-ring",
      )}
      {...dropProps}
    >
      <header className="flex min-w-0 flex-col gap-1">
        <h2 className="text-base font-semibold">{label}</h2>
        <p
          className={cn(
            "flex flex-wrap gap-x-2 text-sm text-muted-foreground tabular-nums",
            pending && "opacity-60",
          )}
        >
          {page ? (
            <>
              <span>{`${String(total)} ${total === 1 ? "lead" : "leads"}`}</span>
              <span>{formatMoney(page.estimated_value_total)}</span>
            </>
          ) : (
            <span>{failed ? "Not loaded" : "Loading…"}</span>
          )}
        </p>
      </header>
      {loading ? (
        <Skeleton className="h-24 w-full" />
      ) : failed && !page ? (
        <div role="alert" className="flex flex-col items-start gap-1 text-sm">
          <p className="text-destructive">{`We couldn't load ${label}.`}</p>
          <button type="button" className="min-h-11 underline" onClick={onRetry}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <p className="rounded-xl border border-dashed p-4 text-center text-sm text-muted-foreground">
          No leads here
        </p>
      ) : (
        <ul aria-label={`${label} leads`} className="flex min-w-0 flex-col gap-2">
          {items.map((lead) => (
            <BoardCard key={lead.id} lead={lead} draggable={draggable} onMove={onMove} />
          ))}
        </ul>
      )}
      {showAll ? (
        <Link
          to="/leads"
          search={{
            status: [status],
            view: "list",
            ...(filters.salespersonId ? { salespersonId: filters.salespersonId } : {}),
            ...(filters.source ? { source: filters.source } : {}),
            ...(filters.projectType ? { projectType: filters.projectType } : {}),
          }}
          className="flex min-h-11 items-center text-sm font-medium underline underline-offset-4"
        >
          {`Show all ${label} leads`}
        </Link>
      ) : null}
    </section>
  );
}
