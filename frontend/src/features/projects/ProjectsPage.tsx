import { useEffect, useEffectEvent, useId, useState, type ReactNode } from "react";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { FolderKanbanIcon, PlusIcon, SearchIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { flattenPages } from "@/lib/pagination";
import { cn } from "@/lib/utils";
import { useProjectsList } from "./api";
import { DEFAULT_STATUSES, PROJECT_STATUSES, STATUS_LABELS, type ProjectStatus } from "./options";
import { ProjectFormDialog } from "./ProjectFormDialog";
import { ProjectsList } from "./ProjectsList";
import type { ProjectsSearch } from "./search";

export const SEARCH_DEBOUNCE_MS = 300;

/** The statuses to put in the URL: undefined when the choice equals the default (not Closed). */
function normalizeStatuses(selected: readonly ProjectStatus[]): ProjectStatus[] | undefined {
  const ordered = PROJECT_STATUSES.filter((status) => selected.includes(status));
  const isDefault =
    ordered.length === DEFAULT_STATUSES.length &&
    ordered.every((status) => DEFAULT_STATUSES.includes(status));
  return isDefault || ordered.length === 0 ? undefined : ordered;
}

/** Status chips (AC5): toggles; the last selected chip can't be turned off. */
function StatusFilter({
  selected,
  onChange,
}: {
  selected: readonly ProjectStatus[];
  onChange: (next: readonly ProjectStatus[]) => void;
}) {
  return (
    <div role="group" aria-label="Filter by status" className="flex flex-wrap gap-2">
      {PROJECT_STATUSES.map((status) => {
        const pressed = selected.includes(status);
        const onlyOne = pressed && selected.length === 1;
        return (
          <Button
            key={status}
            type="button"
            variant="outline"
            aria-pressed={pressed}
            disabled={onlyOne}
            className={cn(
              "rounded-full",
              pressed && "border-primary bg-primary text-primary-foreground hover:bg-primary/90",
              // Keep the last selected chip readable while it can't be turned off.
              onlyOne && "disabled:opacity-100",
            )}
            onClick={() => {
              onChange(pressed ? selected.filter((s) => s !== status) : [...selected, status]);
            }}
          >
            {STATUS_LABELS[status]}
          </Button>
        );
      })}
    </div>
  );
}

/** Search box: typing updates the URL's `q` after a short pause (AC5). */
function SearchBox({
  value,
  onSearch,
}: {
  value: string | undefined;
  onSearch: (q: string) => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState(value ?? "");
  const [synced, setSynced] = useState(value);
  // The URL changed from outside (for example "Clear filters"): show its value.
  if (value !== synced) {
    setSynced(value);
    setDraft(value ?? "");
  }
  const commit = useEffectEvent((q: string) => {
    onSearch(q);
  });

  useEffect(() => {
    const next = draft.trim();
    if (next === (value ?? "")) return;
    const timer = setTimeout(() => {
      commit(next);
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [draft, value]);

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Label htmlFor={id}>Search projects</Label>
      <div className="relative">
        <SearchIcon
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          id={id}
          type="search"
          inputMode="search"
          autoComplete="off"
          maxLength={100}
          placeholder="Name, number or address"
          className="pl-9"
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
          }}
        />
      </div>
    </div>
  );
}

function ListSkeleton() {
  return (
    <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading projects">
      {[0, 1, 2].map((i) => (
        <Skeleton key={i} className="h-24 w-full rounded-xl" />
      ))}
    </div>
  );
}

/**
 * The projects list (S1-008 AC5, AC12, AC13): search, status chips (default: not Closed),
 * "Load more", a table on desktop and cards on phones. Filters live in the URL; `?new=true`
 * opens the create dialog (S1-014's getting-started link uses it).
 */
export function ProjectsPage() {
  const search: ProjectsSearch = useSearch({ from: "/_builder/projects/" });
  const navigate = useNavigate();
  const canManage = usePermission(PERM.PROJECTS_MANAGE);
  const canViewAll = usePermission(PERM.PROJECTS_VIEW_ALL);
  const canSeeMoney = usePermission(PERM.FINANCIALS_VIEW);

  const setSearch = (patch: Partial<ProjectsSearch>, replace = true) => {
    void navigate({
      to: "/projects",
      search: (prev: ProjectsSearch) => {
        const next: ProjectsSearch = { ...prev, ...patch };
        // Drop empty keys so the URL stays short.
        if (!next.status) delete next.status;
        if (!next.q) delete next.q;
        if (!next.new) delete next.new;
        return next;
      },
      replace,
    });
  };

  const selected = search.status ?? DEFAULT_STATUSES;
  const isFiltered = search.status !== undefined || Boolean(search.q);
  const list = useProjectsList({ status: search.status, q: search.q });
  const projects = flattenPages(list.data);
  const emptyDefault = list.isSuccess && projects.length === 0 && !isFiltered;
  // With nothing open, check for closed projects so the empty state doesn't claim there are none.
  const closedProbe = useProjectsList({ status: ["closed"], limit: 1 }, { enabled: emptyDefault });
  const hasClosed = flattenPages(closedProbe.data).length > 0;

  const newButton = canManage ? (
    <Button
      type="button"
      className="w-full sm:w-auto"
      onClick={() => {
        setSearch({ new: true }, false);
      }}
    >
      <PlusIcon aria-hidden="true" />
      New project
    </Button>
  ) : null;

  let body: ReactNode;
  if (list.isPending) {
    body = <ListSkeleton />;
  } else if (projects.length > 0) {
    // Before the error check: a failed "Load more" keeps the pages already loaded.
    body = (
      <div className="flex flex-col gap-4">
        <ProjectsList projects={projects} showMoney={canSeeMoney} />
        <LoadMoreButton
          hasNextPage={list.hasNextPage}
          isFetchingNextPage={list.isFetchingNextPage}
          onLoadMore={() => {
            void list.fetchNextPage();
          }}
          label="Load more projects"
        />
        {list.isFetchNextPageError ? (
          <p role="alert" className="text-sm text-destructive">
            We couldn&apos;t load more projects. Please try again.
          </p>
        ) : null}
      </div>
    );
  } else if (list.isError) {
    body = (
      <Alert variant="destructive">
        <AlertDescription className="flex flex-wrap items-center gap-2">
          <span>We couldn&apos;t load your projects.</span>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void list.refetch();
            }}
          >
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  } else if (isFiltered) {
    body = (
      <EmptyState
        icon={SearchIcon}
        title="No projects match"
        action={
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setSearch({ status: undefined, q: undefined });
            }}
          >
            Clear filters
          </Button>
        }
      >
        Try another search or status.
      </EmptyState>
    );
  } else if (closedProbe.isPending) {
    body = <ListSkeleton />;
  } else if (hasClosed) {
    body = (
      <EmptyState
        icon={FolderKanbanIcon}
        title="No open projects"
        action={
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setSearch({ status: ["closed"] });
            }}
          >
            Show closed projects
          </Button>
        }
      >
        Every project is closed.
      </EmptyState>
    );
  } else if (!canViewAll) {
    body = (
      <EmptyState icon={FolderKanbanIcon} title="You haven't been added to any projects yet.">
        Your projects appear here once a project manager adds you to a team.
      </EmptyState>
    );
  } else if (canManage) {
    body = (
      <EmptyState
        icon={FolderKanbanIcon}
        title="Create your first project"
        action={
          <Button
            type="button"
            onClick={() => {
              setSearch({ new: true }, false);
            }}
          >
            <PlusIcon aria-hidden="true" />
            Create project
          </Button>
        }
      >
        A project holds the address, contract and dates for one job.
      </EmptyState>
    );
  } else {
    body = (
      <EmptyState icon={FolderKanbanIcon} title="No projects yet">
        The owner or a project manager can create the first one.
      </EmptyState>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h1 className="text-2xl font-semibold">Projects</h1>
        {newButton}
      </div>
      <SearchBox
        value={search.q}
        onSearch={(q) => {
          setSearch({ q: q || undefined });
        }}
      />
      <StatusFilter
        selected={selected}
        onChange={(next) => {
          setSearch({ status: normalizeStatuses(next) });
        }}
      />
      <div className="min-w-0">{body}</div>
      {search.new && canManage ? (
        <ProjectFormDialog
          onClose={() => {
            setSearch({ new: undefined });
          }}
        />
      ) : null}
    </div>
  );
}
