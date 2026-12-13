import { useCallback, useState } from "react";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext, useSearch } from "@tanstack/react-router";
import { CalculatorIcon, PlusIcon, SearchXIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatTimestamp } from "@/features/leads/format";
import { useCurrentOrg, usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { RequirePermission } from "@/components/RequirePermission";
import { formatMoney } from "@/lib/money";
import { flattenPages } from "@/lib/pagination";
import { EstimateStatusChip } from "../header/EstimateStatusChip";
import { EstimatesSubNav } from "../EstimatesSubNav";
import { EstimatesFilters } from "./EstimatesFilters";
import { NewEstimateDialog } from "./NewEstimateDialog";
import {
  DEFAULT_FILTERS,
  hasActiveFilters,
  parseEstimatesSearch,
  toEstimatesSearch,
  type EstimateListFilters,
} from "./filters";
import { estimatesInfiniteQuery, type EstimateListItem } from "./queries";

const rowLinkClass =
  "font-medium underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none [overflow-wrap:anywhere]";

function OwnerLink({ estimate, className }: { estimate: EstimateListItem; className?: string }) {
  const { owner } = estimate;
  const label = (
    <>
      {owner.name}
      {owner.archived ? <span className="text-muted-foreground"> (archived)</span> : null}
    </>
  );
  return owner.type === "lead" ? (
    <Link to="/leads/$leadId" params={{ leadId: owner.id }} className={className}>
      {label}
    </Link>
  ) : (
    <Link to="/projects/$projectId" params={{ projectId: owner.id }} className={className}>
      {label}
    </Link>
  );
}

const ownerLinkClass =
  "relative z-10 inline-flex min-h-11 items-center text-sm underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none [overflow-wrap:anywhere]";

function EstimateCard({ estimate, timeZone }: { estimate: EstimateListItem; timeZone?: string }) {
  return (
    <li className="relative flex min-h-11 min-w-0 flex-col gap-1 rounded-lg border p-3 hover:bg-accent/50">
      <Link
        to="/estimates/$estimateId"
        params={{ estimateId: estimate.id }}
        className={`${rowLinkClass} after:absolute after:inset-0 after:content-['']`}
      >
        {estimate.name}
      </Link>
      <OwnerLink estimate={estimate} className={ownerLinkClass} />
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <span>{`v${String(estimate.version)}`}</span>
        <EstimateStatusChip status={estimate.status} />
        <span className="font-medium text-foreground tabular-nums">
          {formatMoney(estimate.grand_total)}
        </span>
      </div>
      <p className="text-xs text-muted-foreground">
        {`Updated ${formatTimestamp(estimate.updated_at, timeZone)}`}
      </p>
    </li>
  );
}

function EstimatesTable({
  estimates,
  timeZone,
}: {
  estimates: EstimateListItem[];
  timeZone?: string;
}) {
  return (
    <Table aria-label="Estimates table">
      <TableHeader>
        <TableRow>
          <TableHead>Estimate</TableHead>
          <TableHead>Lead or project</TableHead>
          <TableHead>Version</TableHead>
          <TableHead>Status</TableHead>
          <TableHead className="text-right">Total</TableHead>
          <TableHead>Updated</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {estimates.map((estimate) => (
          <TableRow key={estimate.id}>
            <TableCell className="max-w-64 whitespace-normal">
              <Link
                to="/estimates/$estimateId"
                params={{ estimateId: estimate.id }}
                className={rowLinkClass}
              >
                {estimate.name}
              </Link>
            </TableCell>
            <TableCell className="max-w-64 whitespace-normal">
              <OwnerLink estimate={estimate} className={ownerLinkClass} />
            </TableCell>
            <TableCell>{`v${String(estimate.version)}`}</TableCell>
            <TableCell>
              <EstimateStatusChip status={estimate.status} />
            </TableCell>
            <TableCell className="text-right tabular-nums">
              {formatMoney(estimate.grand_total)}
            </TableCell>
            <TableCell className="text-muted-foreground">
              {formatTimestamp(estimate.updated_at, timeZone)}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** `/estimates` (S2-013): every estimate across leads and projects, latest version of each. */
function EstimatesListContent() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const navigate = useNavigate();
  const canManage = usePermission(PERM.ESTIMATES_MANAGE);
  const timeZone = useCurrentOrg().data?.timezone;
  const filters = parseEstimatesSearch(useSearch({ strict: false }));
  const [creating, setCreating] = useState(false);

  const applyFilters = useCallback(
    (next: EstimateListFilters) => {
      void navigate({ to: "/estimates", search: toEstimatesSearch(next), replace: true });
    },
    [navigate],
  );

  const query = useInfiniteQuery({
    ...estimatesInfiniteQuery(orgId, filters),
    placeholderData: keepPreviousData,
  });
  const estimates = flattenPages(query.data);
  const firstPage = query.data?.pages[0];
  const filtered = hasActiveFilters(filters);

  const newButton = canManage ? (
    <Button
      type="button"
      className="min-h-11"
      onClick={() => {
        setCreating(true);
      }}
    >
      <PlusIcon aria-hidden="true" />
      New estimate
    </Button>
  ) : null;

  let body;
  if (query.isPending) {
    body = (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading estimates">
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  } else if (query.isError) {
    body = (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-destructive">We couldn&apos;t load the estimates.</p>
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
  } else if (estimates.length === 0) {
    body = filtered ? (
      <EmptyState
        icon={SearchXIcon}
        title="No estimates match"
        action={
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => {
              applyFilters({ ...DEFAULT_FILTERS, sort: filters.sort, order: filters.order });
            }}
          >
            Clear filters
          </Button>
        }
      >
        Try a different search or fewer filters.
      </EmptyState>
    ) : (
      <EmptyState icon={CalculatorIcon} title="No estimates yet" action={newButton}>
        {canManage ? "Create an estimate to start pricing a lead or project." : null}
      </EmptyState>
    );
  } else {
    body = (
      <div className="flex min-w-0 flex-col gap-3" aria-busy={query.isPlaceholderData}>
        <ul aria-label="Estimates" className="flex flex-col gap-3 md:hidden">
          {estimates.map((estimate) => (
            <EstimateCard
              key={estimate.id}
              estimate={estimate}
              {...(timeZone ? { timeZone } : {})}
            />
          ))}
        </ul>
        <div className="hidden md:block">
          <EstimatesTable estimates={estimates} {...(timeZone ? { timeZone } : {})} />
        </div>
        <LoadMoreButton
          hasNextPage={query.hasNextPage}
          isFetchingNextPage={query.isFetchingNextPage}
          onLoadMore={() => {
            void query.fetchNextPage();
          }}
        />
        {firstPage ? (
          <p className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span className="text-muted-foreground">
              {`${String(firstPage.total_count)} ${firstPage.total_count === 1 ? "estimate" : "estimates"}`}
            </span>
            <span>
              Total of accepted estimates:{" "}
              <strong className="tabular-nums">{formatMoney(firstPage.accepted_total)}</strong>
            </span>
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="flex max-w-6xl min-w-0 flex-col gap-4">
      <EstimatesSubNav />
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Estimates</h1>
        {estimates.length > 0 || filtered ? newButton : null}
      </div>
      <EstimatesFilters filters={filters} onChange={applyFilters} />
      {body}
      {canManage ? <NewEstimateDialog open={creating} onOpenChange={setCreating} /> : null}
    </div>
  );
}

/** Reading the list needs `financials.view`; anyone else gets the standard not-allowed screen. */
export function EstimatesListPage() {
  return (
    <RequirePermission anyOf={[PERM.FINANCIALS_VIEW]}>
      <EstimatesListContent />
    </RequirePermission>
  );
}
