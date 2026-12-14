import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouteContext, Link } from "@tanstack/react-router";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useCurrentOrg, usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { formatTimestamp } from "@/features/leads/format";
import { formatMoney } from "@/lib/money";
import { EstimateStatusChip } from "../header/EstimateStatusChip";
import { ownerEstimatesQuery, type EstimateOwner } from "../header/queries";
import { CreateEstimateDialog } from "./CreateEstimateDialog";
import { StartFromTemplateSlot } from "./slots/StartFromTemplateSlot";

/**
 * The estimates of a lead or project (S2-005 AC5, AC10, AC11): cards below `md`, aligned rows
 * from `md` up, newest first. Create actions only for `estimates.manage`.
 */
export function OwnerEstimatesList({ owner }: { owner: EstimateOwner }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const canManage = usePermission(PERM.ESTIMATES_MANAGE);
  const timeZone = useCurrentOrg().data?.timezone;
  const query = useQuery(ownerEstimatesQuery(orgId, owner));
  const [creating, setCreating] = useState(false);

  const actions = canManage ? (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        type="button"
        className="min-h-11"
        onClick={() => {
          setCreating(true);
        }}
      >
        Create estimate
      </Button>
      <StartFromTemplateSlot owner={owner} />
    </div>
  ) : null;

  let body;
  if (query.isPending) {
    body = (
      <div className="flex flex-col gap-2" role="status" aria-label="Loading estimates">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    );
  } else if (query.isError) {
    body = (
      <div role="alert" className="flex flex-col items-start gap-2 text-sm">
        <p>We couldn&apos;t load the estimates.</p>
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          onClick={() => void query.refetch()}
        >
          Try again
        </Button>
      </div>
    );
  } else if (query.data.length === 0) {
    body = (
      <EmptyState title="No estimates yet" action={actions}>
        {canManage ? "Create an estimate to start pricing this job." : null}
      </EmptyState>
    );
  } else {
    body = (
      <ul className="flex min-w-0 flex-col gap-2">
        {query.data.map((estimate) => (
          <li key={estimate.id} className="min-w-0">
            <Link
              to="/estimates/$estimateId"
              params={{ estimateId: estimate.id }}
              className="grid min-h-11 min-w-0 gap-1 rounded-lg border p-3 hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none md:grid-cols-[minmax(0,1fr)_auto_auto_auto_auto] md:items-center md:gap-4"
            >
              <span className="min-w-0 font-medium [overflow-wrap:anywhere]">{estimate.name}</span>
              <span className="flex items-center gap-2 text-sm text-muted-foreground">
                <span>{`v${String(estimate.version)}`}</span>
                <EstimateStatusChip status={estimate.status} />
              </span>
              <span className="font-medium tabular-nums">{formatMoney(estimate.grand_total)}</span>
              <span className="text-xs text-muted-foreground">
                {`Updated ${formatTimestamp(estimate.updated_at, timeZone)}`}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-3">
      {query.isSuccess && query.data.length > 0 ? actions : null}
      {body}
      {canManage ? (
        <CreateEstimateDialog owner={owner} open={creating} onOpenChange={setCreating} />
      ) : null}
    </div>
  );
}
