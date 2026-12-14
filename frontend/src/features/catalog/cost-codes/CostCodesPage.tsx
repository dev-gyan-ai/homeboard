import { useMemo, useState } from "react";
import { ListTreeIcon } from "lucide-react";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { EmptyState } from "@/components/EmptyState";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { LoadStarterSetSlot } from "@/features/seeding/LoadStarterSetSlot";
import { CatalogSubNav } from "../CatalogSubNav";
import { CostCodeFormDialog } from "./CostCodeFormDialog";
import { CostCodeTree } from "./CostCodeTree";
import { useArchiveCostCode, useCostCodes, useRestoreCostCode, type CostCode } from "./queries";
import { buildTree, filterTree } from "./tree";

export const ARCHIVE_BLOCKED_MESSAGE = "Archive or move its sub-codes first.";
export const RESTORE_BLOCKED_MESSAGE = "Restore its parent first.";

type FormState = { editing: CostCode | null; parentId: string | null } | null;

export function CostCodesPage() {
  const canManage = usePermission(PERM.CATALOG_MANAGE);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [query, setQuery] = useState("");
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(new Set());
  const [form, setForm] = useState<FormState>(null);
  const [archiving, setArchiving] = useState<CostCode | null>(null);
  const [archiveError, setArchiveError] = useState<string | null>(null);
  const codes = useCostCodes(includeArchived);
  const archive = useArchiveCostCode();
  const restore = useRestoreCostCode();

  const tree = useMemo(() => buildTree(codes.data ?? []), [codes.data]);
  const filtered = useMemo(() => filterTree(tree, query), [tree, query]);
  const isEmpty = codes.isSuccess && codes.data.length === 0;

  function toggle(id: string) {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function confirmArchive() {
    if (!archiving) return;
    setArchiveError(null);
    try {
      await archive.mutateAsync(archiving.id);
      toast.success(`Archived ${archiving.code}.`);
      setArchiving(null);
    } catch (err) {
      setArchiveError(
        err instanceof ApiError && err.code === "has_active_children"
          ? ARCHIVE_BLOCKED_MESSAGE
          : "We couldn't archive this cost code. Please try again.",
      );
    }
  }

  async function restoreCode(code: CostCode) {
    try {
      await restore.mutateAsync(code.id);
      toast.success(`Restored ${code.code}.`);
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.code === "parent_archived"
          ? RESTORE_BLOCKED_MESSAGE
          : "We couldn't restore this cost code. Please try again.",
      );
    }
  }

  const addButton = canManage ? (
    <Button
      type="button"
      className="min-h-11"
      onClick={() => {
        setForm({ editing: null, parentId: null });
      }}
    >
      Add cost code
    </Button>
  ) : null;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <CatalogSubNav />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">Cost codes</h1>
        {addButton}
      </div>

      {codes.isPending ? (
        <div className="flex flex-col gap-2" aria-label="Loading cost codes">
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
        </div>
      ) : codes.isError ? (
        <div role="alert" className="flex flex-col items-start gap-2 text-sm">
          <p>We couldn&apos;t load the cost codes.</p>
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => void codes.refetch()}
          >
            Try again
          </Button>
        </div>
      ) : (
        <>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="flex-1">
              <Label htmlFor="cost-code-search" className="sr-only">
                Search cost codes
              </Label>
              <Input
                id="cost-code-search"
                type="search"
                placeholder="Search by code or name"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                }}
                className="min-h-11"
              />
            </div>
            <div className="flex min-h-11 items-center gap-2">
              <Switch
                id="cost-code-archived"
                checked={includeArchived}
                onCheckedChange={setIncludeArchived}
              />
              <Label htmlFor="cost-code-archived">Include archived</Label>
            </div>
          </div>
          {isEmpty ? (
            <EmptyState icon={ListTreeIcon} title="No cost codes yet" action={addButton}>
              Cost codes classify every estimate line and cost.
              <LoadStarterSetSlot context="cost-codes" />
            </EmptyState>
          ) : filtered.nodes.length === 0 ? (
            <p className="text-sm text-muted-foreground">No cost codes match your search.</p>
          ) : (
            <CostCodeTree
              nodes={filtered.nodes}
              collapsed={collapsed}
              forceExpanded={filtered.expand}
              canManage={canManage}
              onToggle={toggle}
              onEdit={(code) => {
                setForm({ editing: code, parentId: null });
              }}
              onAddChild={(code) => {
                setForm({ editing: null, parentId: code.id });
              }}
              onArchive={(code) => {
                setArchiveError(null);
                setArchiving(code);
              }}
              onRestore={(code) => void restoreCode(code)}
            />
          )}
        </>
      )}

      <CostCodeFormDialog
        open={form !== null}
        editing={form?.editing ?? null}
        defaultParentId={form?.parentId ?? null}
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
              {`Archive ${archiving?.code ?? ""} ${archiving?.name ?? ""}?`}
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
