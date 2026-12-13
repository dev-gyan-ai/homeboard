import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useRouteContext } from "@tanstack/react-router";
import { BellIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { formatCalendarDate } from "../format";
import { leadTitleLinkClass } from "../LeadCard";
import { LeadsSubNav } from "../LeadsSubNav";
import { LEAD_STATUS_LABELS } from "../options";
import { followUpsDueQuery, type FollowUp, type FollowUpScope } from "./queries";

const GROUPS: { bucket: FollowUp["bucket"]; title: string }[] = [
  { bucket: "overdue", title: "Overdue" },
  { bucket: "today", title: "Today" },
  { bucket: "upcoming", title: "Upcoming (next 7 days)" },
];

function ScopeToggle({
  scope,
  onChange,
}: {
  scope: FollowUpScope;
  onChange: (scope: FollowUpScope) => void;
}) {
  const options: { value: FollowUpScope; label: string }[] = [
    { value: "mine", label: "Mine" },
    { value: "all", label: "Everyone" },
  ];
  return (
    <div role="group" aria-label="Whose follow-ups" className="flex gap-2">
      {options.map((option) => (
        <Button
          key={option.value}
          type="button"
          variant={scope === option.value ? "default" : "outline"}
          aria-pressed={scope === option.value}
          className="min-h-11"
          onClick={() => {
            onChange(option.value);
          }}
        >
          {option.label}
        </Button>
      ))}
    </div>
  );
}

function FollowUpRow({ followUp, showAssignee }: { followUp: FollowUp; showAssignee: boolean }) {
  return (
    <li className="flex min-w-0 flex-col gap-1 rounded-xl border p-3">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <Link
          to="/leads/$leadId"
          params={{ leadId: followUp.lead_id }}
          className={leadTitleLinkClass}
        >
          {followUp.lead_title}
        </Link>
        <div className="flex flex-wrap items-center gap-1">
          <Badge variant="secondary">{LEAD_STATUS_LABELS[followUp.lead_status]}</Badge>
          {followUp.bucket === "overdue" ? <Badge variant="destructive">Overdue</Badge> : null}
        </div>
      </div>
      <p className="text-sm">{`Follow up on ${formatCalendarDate(followUp.due_on)}`}</p>
      {showAssignee ? (
        <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
          {`Assigned to ${followUp.assignee.display_name}`}
        </p>
      ) : null}
      {followUp.note ? (
        <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">{followUp.note}</p>
      ) : null}
    </li>
  );
}

function DueList({ scope }: { scope: FollowUpScope }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const query = useQuery(followUpsDueQuery(orgId, scope));

  if (query.isPending) {
    return (
      <div aria-busy="true" aria-label="Loading follow-ups" className="flex flex-col gap-2">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    );
  }
  if (query.isError) {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-destructive">We couldn&apos;t load follow-ups.</span>
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          onClick={() => {
            void query.refetch();
          }}
        >
          Try again
        </Button>
      </div>
    );
  }
  const rows = query.data;
  if (rows.length === 0) {
    return (
      <EmptyState icon={BellIcon} title="Nothing due">
        {scope === "mine"
          ? "No follow-ups assigned to you are due in the next 7 days."
          : "No follow-ups are due in the next 7 days."}
      </EmptyState>
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-6">
      {GROUPS.map(({ bucket, title }) => {
        // The server sorts by date; each group keeps that order.
        const items = rows.filter((f) => f.bucket === bucket);
        if (items.length === 0) return null;
        return (
          <section
            key={bucket}
            aria-labelledby={`due-${bucket}`}
            className="flex min-w-0 flex-col gap-2"
          >
            <h2 id={`due-${bucket}`} className="text-lg font-semibold">
              {`${title} (${String(items.length)})`}
            </h2>
            <ul className="flex min-w-0 flex-col gap-2">
              {items.map((f) => (
                <FollowUpRow key={f.id} followUp={f} showAssignee={scope === "all"} />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

/**
 * `/leads/follow-ups` (S1-005 AC5, AC12): open follow-ups grouped as Overdue, Today and Upcoming
 * (next 7 days), sorted by date, each linking to its lead. Buckets come from the server, computed
 * in the organization's time zone. "Mine" by default; "Everyone" shows the whole team's.
 */
export function FollowUpsDuePage() {
  const [scope, setScope] = useState<FollowUpScope>("mine");
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <LeadsSubNav />
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Follow-ups due</h1>
        <ScopeToggle scope={scope} onChange={setScope} />
      </div>
      <DueList scope={scope} />
    </div>
  );
}
