import { useCallback, useEffect, useState } from "react";
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext, useSearch } from "@tanstack/react-router";
import { PlusIcon, SearchXIcon, TargetIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { meQuery } from "@/features/auth/meQuery";
import { flattenPages } from "@/lib/pagination";
import {
  DEFAULT_LEAD_FILTERS,
  hasActiveFilters,
  parseLeadsSearch,
  toLeadsSearch,
  type LeadListFilters,
  type LeadsSearch,
} from "./filters";
import { LeadFilters } from "./LeadFilters";
import { LeadList } from "./LeadList";
import { LeadsSubNav } from "./LeadsSubNav";
import { leadsInfiniteQuery, spamCountQuery } from "./queries";
import { getLeadsPrefs, setLeadsPrefs, type LeadsPrefs } from "./viewPreference";

type Startup = { kind: "ready" } | { kind: "board" } | { kind: "restore"; search: LeadsSearch };

/**
 * What to do on arrival (S1-004 AC6): go to the remembered board unless the user just chose the
 * List tab (`?view=list`); otherwise apply the remembered filters when the URL has none.
 */
function decideStartup(
  prefs: LeadsPrefs | null,
  view: "list" | undefined,
  filters: LeadListFilters,
): Startup {
  if (!prefs) return { kind: "ready" };
  if (prefs.view === "board" && view !== "list") return { kind: "board" };
  const stored = prefs.salespersonId ?? prefs.source ?? prefs.projectType;
  if (!stored || hasActiveFilters(filters)) return { kind: "ready" };
  return {
    kind: "restore",
    search: toLeadsSearch({
      ...filters,
      salespersonId: prefs.salespersonId ?? "",
      source: prefs.source ?? "",
      projectType: prefs.projectType ?? "",
    }),
  };
}

/** `/leads` (S1-003 AC4, AC11, AC12): filters in the URL, paginated list, totals, empty states. */
export function LeadsPage() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const userId = useQuery(meQuery).data?.user.id;
  const navigate = useNavigate();
  const { filters, view } = parseLeadsSearch(useSearch({ strict: false }));

  const [startup, setStartup] = useState<Startup>(() =>
    userId ? decideStartup(getLeadsPrefs(userId, orgId), view, filters) : { kind: "ready" },
  );

  useEffect(() => {
    if (startup.kind === "board") {
      void navigate({ to: "/leads/board", replace: true });
    } else if (startup.kind === "restore") {
      void navigate({ to: "/leads", search: startup.search, replace: true }).then(() => {
        setStartup({ kind: "ready" });
      });
    }
  }, [startup, navigate]);

  // Remember the list view and the shared filters on this device.
  const ready = startup.kind === "ready";
  useEffect(() => {
    if (!ready || !userId) return;
    const prefs: LeadsPrefs = { view: "list" };
    if (filters.salespersonId) prefs.salespersonId = filters.salespersonId;
    if (filters.source) prefs.source = filters.source;
    if (filters.projectType) prefs.projectType = filters.projectType;
    setLeadsPrefs(userId, orgId, prefs);
  }, [ready, userId, orgId, filters.salespersonId, filters.source, filters.projectType]);

  const applyFilters = useCallback(
    (next: LeadListFilters) => {
      void navigate({ to: "/leads", search: toLeadsSearch(next), replace: true });
    },
    [navigate],
  );

  const query = useInfiniteQuery({
    ...leadsInfiniteQuery(orgId, filters),
    enabled: ready,
    placeholderData: keepPreviousData,
  });
  const leads = flattenPages(query.data);
  const firstPage = query.data?.pages[0];
  const filtered = hasActiveFilters(filters);
  const spamCount = useQuery({ ...spamCountQuery(orgId), enabled: ready }).data ?? 0;

  function clearFilters() {
    applyFilters({ ...DEFAULT_LEAD_FILTERS, sort: filters.sort, order: filters.order });
  }

  let body;
  if (!ready || query.isPending) {
    body = (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading leads">
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  } else if (query.isError) {
    body = (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-destructive">We couldn&apos;t load your leads.</p>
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
    );
  } else if (leads.length === 0) {
    body = filtered ? (
      <EmptyState
        icon={SearchXIcon}
        title="No leads match these filters"
        action={
          <Button type="button" variant="outline" onClick={clearFilters}>
            Clear filters
          </Button>
        }
      >
        Try a different search or fewer filters.
      </EmptyState>
    ) : (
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
  } else {
    body = (
      <div className="flex min-w-0 flex-col gap-3" aria-busy={query.isPlaceholderData}>
        <LeadList
          leads={leads}
          totals={{
            total_count: firstPage?.total_count ?? leads.length,
            open_estimated_value_total: firstPage?.open_estimated_value_total ?? "0.00",
          }}
        />
        <LoadMoreButton
          hasNextPage={query.hasNextPage}
          isFetchingNextPage={query.isFetchingNextPage}
          onLoadMore={() => {
            void query.fetchNextPage();
          }}
        />
      </div>
    );
  }

  return (
    <div className="flex max-w-6xl min-w-0 flex-col gap-4">
      <div className="sticky top-0 z-10 flex items-center justify-between gap-3 bg-background py-2">
        <h1 className="text-2xl font-semibold">Leads</h1>
        <Button asChild>
          <Link to="/leads/new">
            <PlusIcon aria-hidden="true" />
            Add lead
          </Link>
        </Button>
      </div>
      <LeadsSubNav />
      {ready ? <LeadFilters filters={filters} onChange={applyFilters} /> : null}
      {ready && !filters.possibleSpam && spamCount > 0 ? (
        <Button
          type="button"
          variant="outline"
          className="h-11 self-start whitespace-normal"
          onClick={() => {
            applyFilters({ ...filters, possibleSpam: true });
          }}
        >
          {spamCount === 1
            ? "1 possible spam lead to review"
            : `${String(spamCount)} possible spam leads to review`}
        </Button>
      ) : null}
      {body}
    </div>
  );
}
