import { useEffect, useState } from "react";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { Link, useRouteContext } from "@tanstack/react-router";
import { LayoutTemplateIcon, SearchXIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { LoadStarterSetSlot } from "@/features/seeding/LoadStarterSetSlot";
import { formatMoney } from "@/lib/money";
import { flattenPages } from "@/lib/pagination";
import { EstimatesSubNav } from "../EstimatesSubNav";
import { ArchiveTemplateButton } from "./ArchiveTemplateButton";
import { EditTemplateDialog } from "./EditTemplateDialog";
import { templatesInfiniteQuery } from "./queries";
import type { Template } from "./types";

function TemplateRow({ template, canManage }: { template: Template; canManage: boolean }) {
  const [editing, setEditing] = useState(false);
  const count = template.line_count;
  return (
    <li className="flex min-w-0 flex-col gap-2 rounded-lg border p-3 md:grid md:grid-cols-[minmax(0,1fr)_auto_auto_auto] md:items-center md:gap-4">
      <div className="flex min-w-0 flex-col gap-1">
        <Link
          to="/estimates/templates/$templateId"
          params={{ templateId: template.id }}
          className="flex min-h-11 w-fit items-center font-medium underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none [overflow-wrap:anywhere]"
        >
          {template.name}
        </Link>
        {template.description ? (
          <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">
            {template.description}
          </p>
        ) : null}
      </div>
      <span className="text-sm text-muted-foreground">
        {`${String(count)} ${count === 1 ? "line" : "lines"}`}
      </span>
      <span className="font-medium tabular-nums">{formatMoney(template.grand_total)}</span>
      {canManage ? (
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            aria-label={`Edit details of ${template.name}`}
            onClick={() => {
              setEditing(true);
            }}
          >
            Edit details
          </Button>
          <ArchiveTemplateButton templateId={template.id} name={template.name} />
          <EditTemplateDialog template={template} open={editing} onOpenChange={setEditing} />
        </div>
      ) : (
        <span className="hidden md:block" />
      )}
    </li>
  );
}

/**
 * The Templates list (S2-010 AC2, AC11): name, description, line count and total, sorted by
 * name, searchable. Cards below `md`, aligned rows from `md`. Edit and Archive need
 * `estimates.manage`; Office opens templates read-only.
 */
export function TemplatesPage() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const canManage = usePermission(PERM.ESTIMATES_MANAGE);
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => {
      setQ(search.trim());
    }, 250);
    return () => {
      clearTimeout(timer);
    };
  }, [search]);
  const query = useInfiniteQuery({
    ...templatesInfiniteQuery(orgId, q),
    placeholderData: keepPreviousData,
  });
  const templates = flattenPages(query.data);

  let body;
  if (query.isPending) {
    body = (
      <div role="status" aria-label="Loading templates" className="flex flex-col gap-3">
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    );
  } else if (query.isError) {
    body = (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-destructive">We couldn&apos;t load the templates.</p>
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
  } else if (templates.length === 0) {
    body = q ? (
      <EmptyState icon={SearchXIcon} title="No templates match">
        Try a different search.
      </EmptyState>
    ) : (
      <EmptyState
        icon={LayoutTemplateIcon}
        title="No templates yet. Save an estimate as a template to reuse it"
        action={<LoadStarterSetSlot context="templates" />}
      >
        Open an estimate and choose Save as template.
      </EmptyState>
    );
  } else {
    body = (
      <div className="flex min-w-0 flex-col gap-3" aria-busy={query.isPlaceholderData}>
        <ul aria-label="Templates" className="flex flex-col gap-3">
          {templates.map((template) => (
            <TemplateRow key={template.id} template={template} canManage={canManage} />
          ))}
        </ul>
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
    <div className="flex min-w-0 flex-col gap-4">
      <EstimatesSubNav />
      <h1 className="text-2xl font-semibold">Templates</h1>
      <div className="flex max-w-md flex-col gap-2">
        <Label htmlFor="template-search">Search templates</Label>
        <Input
          id="template-search"
          type="search"
          autoComplete="off"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
          }}
        />
      </div>
      {body}
    </div>
  );
}
