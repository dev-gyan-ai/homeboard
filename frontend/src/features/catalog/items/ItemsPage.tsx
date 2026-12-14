import { useEffect, useId, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useNavigate, useRouteContext, useSearch } from "@tanstack/react-router";
import { PackageIcon, SearchXIcon, SlidersHorizontalIcon } from "lucide-react";
import { toast } from "sonner";
import { z } from "zod";
import { ApiError, errorDetails } from "@/api/errors";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { LoadStarterSetSlot } from "@/features/seeding/LoadStarterSetSlot";
import { formatMoney } from "@/lib/money";
import { formatPercent } from "@/lib/numbers";
import { flattenPages } from "@/lib/pagination";
import { DESKTOP_QUERY, useMediaQuery } from "@/lib/useMediaQuery";
import { CatalogSubNav } from "../CatalogSubNav";
import { CostCodePicker } from "../cost-codes/CostCodePicker";
import { COST_TYPES, COST_TYPE_LABELS, isCostType } from "./costTypes";
import { ItemFormDialog, selectClass } from "./ItemFormDialog";
import { ItemRowActions } from "./ItemRowActions";
import { restoreItemError } from "./messages";
import {
  EMPTY_FILTERS,
  itemsInfiniteQuery,
  useArchiveItem,
  useRestoreItem,
  type CatalogItem,
  type ItemFilters,
} from "./queries";

const SEARCH_DEBOUNCE_MS = 250;
const MARKUP_FALLBACK = "Estimate default";

// Invalid values in the URL are ignored.
const searchSchema = z.object({
  q: z.string().trim().max(100).optional().catch(undefined),
  type: z.string().optional().catch(undefined),
  code: z.string().max(64).optional().catch(undefined),
  archived: z
    .union([z.literal("1"), z.literal(1), z.literal(true)])
    .optional()
    .catch(undefined),
  sort: z.enum(["name", "cost_code"]).optional().catch(undefined),
});

function parseFilters(raw: unknown): ItemFilters {
  const parsed = searchSchema.safeParse(raw);
  if (!parsed.success) return EMPTY_FILTERS;
  const { q, type, code, archived, sort } = parsed.data;
  return {
    q: q ?? "",
    costType: isCostType(type) ? type : "",
    costCodeId: code ?? "",
    includeArchived: archived !== undefined,
    sort: sort ?? "name",
  };
}

function toSearch(filters: ItemFilters) {
  return {
    q: filters.q || undefined,
    type: filters.costType || undefined,
    code: filters.costCodeId || undefined,
    archived: filters.includeArchived ? "1" : undefined,
    sort: filters.sort === "name" ? undefined : filters.sort,
  };
}

function hasFilters(f: ItemFilters): boolean {
  return f.q !== "" || f.costType !== "" || f.costCodeId !== "" || f.includeArchived;
}

type ItemsFormState = { editing: CatalogItem | null } | null;

/** Catalog items (S2-004): filters in the URL, table from `md`, cards below, add/edit/archive. */
export function ItemsPage() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const navigate = useNavigate();
  const canManage = usePermission(PERM.CATALOG_MANAGE);
  const isDesktop = useMediaQuery(DESKTOP_QUERY);
  const filters = parseFilters(useSearch({ strict: false }));
  const uid = useId();
  const [text, setText] = useState(filters.q);
  const [panelOpen, setPanelOpen] = useState(false);
  const [form, setForm] = useState<ItemsFormState>(null);
  const [archiving, setArchiving] = useState<CatalogItem | null>(null);
  const [archiveError, setArchiveError] = useState<string | null>(null);
  const archive = useArchiveItem();
  const restore = useRestoreItem();

  // The URL is the source of truth: the box follows it when it changes from outside.
  const [seenQ, setSeenQ] = useState(filters.q);
  if (seenQ !== filters.q) {
    setSeenQ(filters.q);
    if (filters.q !== text.trim()) setText(filters.q);
  }

  function setFilters(next: ItemFilters) {
    void navigate({ to: "/catalog/items", search: toSearch(next), replace: true });
  }

  useEffect(() => {
    const trimmed = text.trim();
    if (trimmed === filters.q) return;
    const timer = setTimeout(() => {
      void navigate({
        to: "/catalog/items",
        search: toSearch({ ...filters, q: trimmed }),
        replace: true,
      });
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text, filters, navigate]);

  const query = useInfiniteQuery(itemsInfiniteQuery(orgId, filters));
  const items = flattenPages(query.data);
  const total = query.data?.pages[0]?.total_count;
  const filtered = hasFilters(filters);

  function clearFilters() {
    setText("");
    setFilters(EMPTY_FILTERS);
  }

  async function confirmArchive() {
    if (!archiving) return;
    setArchiveError(null);
    try {
      await archive.mutateAsync(archiving.id);
      toast.success(`Archived ${archiving.name}.`);
      setArchiving(null);
    } catch {
      setArchiveError("We couldn't archive this item. Please try again.");
    }
  }

  async function restoreItem(item: CatalogItem) {
    try {
      await restore.mutateAsync(item.id);
      toast.success(`Restored ${item.name}.`);
    } catch (err) {
      toast.error(restoreItemError(err));
    }
  }

  const addButton = canManage ? (
    <Button
      type="button"
      className="min-h-11"
      onClick={() => {
        setForm({ editing: null });
      }}
    >
      Add item
    </Button>
  ) : null;

  const actions = (item: CatalogItem) =>
    canManage ? (
      <ItemRowActions
        item={item}
        onEdit={(it) => {
          setForm({ editing: it });
        }}
        onArchive={(it) => {
          setArchiveError(null);
          setArchiving(it);
        }}
        onRestore={(it) => void restoreItem(it)}
      />
    ) : null;

  let body;
  if (query.isPending) {
    body = (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading items">
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    );
  } else if (query.isError) {
    const badText =
      query.error instanceof ApiError &&
      query.error.status === 422 &&
      errorDetails(query.error).some((d) => d.code === "invalid_characters");
    body = (
      <div role="alert" className="flex flex-col items-start gap-2 text-sm">
        <p>
          {badText
            ? "The search text has characters we can't use. Please change it."
            : "We couldn't load the catalog items."}
        </p>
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
  } else if (items.length === 0) {
    body = filtered ? (
      <EmptyState
        icon={SearchXIcon}
        title="No items match"
        action={
          <Button type="button" variant="outline" className="min-h-11" onClick={clearFilters}>
            Clear filters
          </Button>
        }
      >
        Try a different search, or clear the filters.
      </EmptyState>
    ) : (
      <EmptyState icon={PackageIcon} title="No catalog items yet" action={addButton}>
        Catalog items hold the cost type, unit, unit cost and markup you use again and again.
        <LoadStarterSetSlot context="items" />
      </EmptyState>
    );
  } else {
    body = (
      <>
        {total !== undefined ? (
          <p className="text-sm text-muted-foreground">
            {total === 1 ? "1 item" : `${String(total)} items`}
          </p>
        ) : null}
        {isDesktop ? (
          <ItemsTable items={items} actions={actions} />
        ) : (
          <ItemCards items={items} actions={actions} />
        )}
        <LoadMoreButton
          hasNextPage={query.hasNextPage}
          isFetchingNextPage={query.isFetchingNextPage}
          onLoadMore={() => {
            void query.fetchNextPage();
          }}
        />
      </>
    );
  }

  const showPanel = isDesktop || panelOpen;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <CatalogSubNav />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">Items</h1>
        {addButton}
      </div>

      <div className="flex flex-col gap-3">
        <div className="flex items-end gap-2">
          <div className="flex min-w-0 flex-1 flex-col gap-2">
            <Label htmlFor={`${uid}-search`} className="sr-only">
              Search items
            </Label>
            <Input
              id={`${uid}-search`}
              type="search"
              placeholder="Search by name or cost code"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
              }}
              className="min-h-11"
            />
          </div>
          {isDesktop ? null : (
            <Button
              type="button"
              variant="outline"
              className="min-h-11"
              aria-expanded={panelOpen}
              aria-controls={`${uid}-filters`}
              onClick={() => {
                setPanelOpen((open) => !open);
              }}
            >
              <SlidersHorizontalIcon aria-hidden="true" />
              Filters
            </Button>
          )}
        </div>
        {showPanel ? (
          <div
            id={`${uid}-filters`}
            className="grid gap-3 rounded-lg border p-3 md:grid-cols-4 md:items-end md:border-0 md:p-0"
          >
            <div className="flex flex-col gap-2">
              <Label htmlFor={`${uid}-type`}>Cost type</Label>
              <select
                id={`${uid}-type`}
                className={selectClass}
                value={filters.costType}
                onChange={(e) => {
                  const value = e.target.value;
                  setFilters({ ...filters, costType: isCostType(value) ? value : "" });
                }}
              >
                <option value="">All types</option>
                {COST_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {COST_TYPE_LABELS[type]}
                  </option>
                ))}
              </select>
            </div>
            <CostCodePicker
              label="Cost code filter"
              value={filters.costCodeId || null}
              allowEmpty
              onChange={(id) => {
                setFilters({ ...filters, costCodeId: id ?? "" });
              }}
            />
            <div className="flex flex-col gap-2">
              <Label htmlFor={`${uid}-sort`}>Sort by</Label>
              <select
                id={`${uid}-sort`}
                className={selectClass}
                value={filters.sort}
                onChange={(e) => {
                  setFilters({
                    ...filters,
                    sort: e.target.value === "cost_code" ? "cost_code" : "name",
                  });
                }}
              >
                <option value="name">Name</option>
                <option value="cost_code">Cost code</option>
              </select>
            </div>
            <div className="flex min-h-11 items-center gap-2">
              <Switch
                id={`${uid}-archived`}
                checked={filters.includeArchived}
                onCheckedChange={(checked) => {
                  setFilters({ ...filters, includeArchived: checked });
                }}
              />
              <Label htmlFor={`${uid}-archived`}>Include archived</Label>
            </div>
          </div>
        ) : null}
      </div>

      {body}

      <ItemFormDialog
        open={form !== null}
        editing={form?.editing ?? null}
        onClose={() => {
          setForm(null);
        }}
      />

      <AlertDialog
        open={archiving !== null}
        onOpenChange={(next) => {
          if (!next) {
            setArchiving(null);
            setArchiveError(null);
          }
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle className="[overflow-wrap:anywhere]">
              {`Archive ${archiving?.name ?? ""}?`}
            </AlertDialogTitle>
            <AlertDialogDescription>
              It disappears from pickers but stays on existing estimate lines. You can restore it
              later.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {archiveError ? (
            <p role="alert" className="text-sm text-destructive">
              {archiveError}
            </p>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={archive.isPending}>Cancel</AlertDialogCancel>
            <Button
              type="button"
              variant="destructive"
              disabled={archive.isPending}
              onClick={() => void confirmArchive()}
            >
              {archive.isPending ? "Archiving…" : "Archive"}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

type RowProps = { items: CatalogItem[]; actions: (item: CatalogItem) => React.ReactNode };

function CostCodeLabel({ item }: { item: CatalogItem }) {
  return (
    <>
      <span className="font-mono">{item.cost_code.code}</span> {item.cost_code.name}
      {item.cost_code.archived ? (
        <span className="text-muted-foreground"> (archived code)</span>
      ) : null}
    </>
  );
}

function ItemsTable({ items, actions }: RowProps) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Name</TableHead>
          <TableHead>Cost code</TableHead>
          <TableHead>Cost type</TableHead>
          <TableHead>Unit</TableHead>
          <TableHead className="text-right">Unit cost</TableHead>
          <TableHead className="text-right">Markup</TableHead>
          <TableHead>
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {items.map((item) => (
          <TableRow key={item.id}>
            <TableCell className="font-medium [overflow-wrap:anywhere] whitespace-normal">
              {item.name}
              {item.archived ? (
                <Badge variant="secondary" className="ml-2">
                  Archived
                </Badge>
              ) : null}
            </TableCell>
            <TableCell className="whitespace-normal">
              <CostCodeLabel item={item} />
            </TableCell>
            <TableCell>{COST_TYPE_LABELS[item.cost_type]}</TableCell>
            <TableCell>{item.unit}</TableCell>
            <TableCell className="text-right">{formatMoney(item.unit_cost)}</TableCell>
            <TableCell className="text-right">
              {item.default_markup_pct === null
                ? MARKUP_FALLBACK
                : formatPercent(item.default_markup_pct)}
            </TableCell>
            <TableCell className="text-right">{actions(item)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function ItemCards({ items, actions }: RowProps) {
  return (
    <ul className="flex flex-col gap-3" aria-label="Catalog items">
      {items.map((item) => (
        <li key={item.id} className="flex min-h-11 items-start gap-2 rounded-lg border p-3">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <p className="font-medium [overflow-wrap:anywhere]">
              {item.name}
              {item.archived ? (
                <Badge variant="secondary" className="ml-2">
                  Archived
                </Badge>
              ) : null}
            </p>
            <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">
              <CostCodeLabel item={item} />
            </p>
            <p className="text-sm">
              {COST_TYPE_LABELS[item.cost_type]} · {formatMoney(item.unit_cost)} per {item.unit}
            </p>
            <p className="text-sm text-muted-foreground">
              Markup:{" "}
              {item.default_markup_pct === null
                ? MARKUP_FALLBACK
                : formatPercent(item.default_markup_pct)}
            </p>
          </div>
          {actions(item)}
        </li>
      ))}
    </ul>
  );
}
