import { useCallback, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext, useSearch } from "@tanstack/react-router";
import { PlusIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { meQuery } from "@/features/auth/meQuery";
import { LeadsSubNav } from "../LeadsSubNav";
import { getLeadsPrefs, setLeadsPrefs, type LeadsPrefs } from "../viewPreference";
import { Board } from "./Board";
import { parseBoardSearch, type BoardFilters as Filters } from "./boardQueries";
import { BoardFilters } from "./BoardFilters";

function toSearch(filters: Filters) {
  return {
    ...(filters.salespersonId ? { salespersonId: filters.salespersonId } : {}),
    ...(filters.source ? { source: filters.source } : {}),
    ...(filters.projectType ? { projectType: filters.projectType } : {}),
  };
}

const hasFilters = (f: Filters) => Boolean(f.salespersonId || f.source || f.projectType);

/**
 * `/leads/board` (S1-004): the pipeline as columns. Filters live in the URL; with none in the URL
 * the ones remembered on this device are applied (AC6), and the board view is remembered so
 * `/leads` opens it next time.
 */
export function BoardPage() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const userId = useQuery(meQuery).data?.user.id;
  const navigate = useNavigate();
  const filters = parseBoardSearch(useSearch({ strict: false }));

  const [restore, setRestore] = useState<Filters | null>(() => {
    if (!userId || hasFilters(filters)) return null;
    const prefs = getLeadsPrefs(userId, orgId);
    if (!prefs) return null;
    const stored: Filters = {
      salespersonId: prefs.salespersonId ?? "",
      source: prefs.source ?? "",
      projectType: prefs.projectType ?? "",
    };
    return hasFilters(stored) ? stored : null;
  });

  useEffect(() => {
    if (!restore) return;
    void navigate({ to: "/leads/board", search: toSearch(restore), replace: true }).then(() => {
      setRestore(null);
    });
  }, [restore, navigate]);

  const ready = restore === null;
  useEffect(() => {
    if (!ready || !userId) return;
    const prefs: LeadsPrefs = { view: "board" };
    if (filters.salespersonId) prefs.salespersonId = filters.salespersonId;
    if (filters.source) prefs.source = filters.source;
    if (filters.projectType) prefs.projectType = filters.projectType;
    setLeadsPrefs(userId, orgId, prefs);
  }, [ready, userId, orgId, filters.salespersonId, filters.source, filters.projectType]);

  const applyFilters = useCallback(
    (next: Filters) => {
      void navigate({ to: "/leads/board", search: toSearch(next), replace: true });
    },
    [navigate],
  );

  return (
    <div className="flex min-w-0 flex-col gap-4">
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
      {ready ? <BoardFilters filters={filters} onChange={applyFilters} /> : null}
      <Board filters={filters} enabled={ready} />
    </div>
  );
}
