import { useMemo, useState, type ReactNode } from "react";
import { PlusIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import type { SheetActions } from "./actions";
import { AddGroupDialog } from "./AddGroupDialog";
import { AddLineDialog } from "./AddLineDialog";
import { sheetErrorMessage } from "./errors";
import { GroupHeader } from "./GroupSection";
import { LineItem } from "./LineItem";
import { partitionLines } from "./sections";
import { TotalsPanel } from "./TotalsPanel";
import type { SheetLine, SheetView } from "./types";

export type SheetEditorProps = {
  view: SheetView;
  /** False renders everything as text: no inputs, menus or add buttons. */
  editable: boolean;
  actions: SheetActions;
  /** Extra buttons next to "Add group" (the catalog picker, S2-007). */
  toolbar?: ReactNode;
  renderLineExtra?: ((line: SheetLine) => ReactNode) | undefined;
};

function CollapsibleList({
  title,
  count,
  children,
}: {
  title: string;
  count: number;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(true);
  return (
    <section className="flex flex-col gap-2" aria-label={title}>
      <Button
        type="button"
        variant="ghost"
        className="min-h-11 w-fit px-2 text-lg font-semibold"
        aria-expanded={open}
        onClick={() => {
          setOpen((value) => !value);
        }}
      >
        {`${title} (${String(count)})`}
      </Button>
      {open ? children : null}
    </section>
  );
}

/**
 * The estimate sheet: groups with their lines, the Optional and Alternates lists, and the
 * totals panel (S2-006). It only draws server data and calls `actions`; the same component
 * serves estimate templates (S2-010) with their own actions.
 */
export function SheetEditor({
  view,
  editable,
  actions,
  toolbar,
  renderLineExtra,
}: SheetEditorProps) {
  const [pending, setPending] = useState(0);
  const [addGroupOpen, setAddGroupOpen] = useState(false);
  const [lineDialog, setLineDialog] = useState<{ groupId?: string; groupName?: string } | null>(
    null,
  );
  const [panelError, setPanelError] = useState<string | null>(null);

  // Wraps every action so the totals panel can show "Updating…" while a change is saving.
  const tracked = useMemo<SheetActions>(() => {
    const track = async (task: (a: SheetActions) => Promise<void>): Promise<void> => {
      setPending((n) => n + 1);
      try {
        await task(actions);
      } finally {
        setPending((n) => n - 1);
      }
    };
    return {
      addGroup: (input) => track((a) => a.addGroup(input)),
      renameGroup: (id, name) => track((a) => a.renameGroup(id, name)),
      deleteGroup: (id) => track((a) => a.deleteGroup(id)),
      reorderGroups: (ids) => track((a) => a.reorderGroups(ids)),
      addLine: (input) => track((a) => a.addLine(input)),
      updateLine: (id, patch) => track((a) => a.updateLine(id, patch)),
      deleteLine: (id) => track((a) => a.deleteLine(id)),
      duplicateLine: (id) => track((a) => a.duplicateLine(id)),
      moveLine: (id, groupId, position) => track((a) => a.moveLine(id, groupId, position)),
      setGlobalMarkup: (value) => track((a) => a.setGlobalMarkup(value)),
      setTaxRate: (value) => track((a) => a.setTaxRate(value)),
    };
  }, [actions]);

  const parts = useMemo(() => partitionLines(view.lines), [view.lines]);
  const groupSizes = useMemo(() => {
    const sizes = new Map<string, number>();
    for (const line of view.lines) sizes.set(line.group_id, (sizes.get(line.group_id) ?? 0) + 1);
    return sizes;
  }, [view.lines]);
  const groupIds = useMemo(() => view.groups.map((group) => group.id), [view.groups]);
  const groupNames = useMemo(
    () => new Map(view.groups.map((group) => [group.id, group.name])),
    [view.groups],
  );

  function renderLine(line: SheetLine, siblings: readonly SheetLine[], showGroup = false) {
    return (
      <LineItem
        key={line.id}
        line={line}
        groups={view.groups}
        siblings={siblings}
        groupSizes={groupSizes}
        editable={editable}
        actions={tracked}
        groupName={showGroup ? groupNames.get(line.group_id) : undefined}
        extra={renderLineExtra?.(line)}
      />
    );
  }

  let body: ReactNode;
  if (view.groups.length === 0) {
    body = (
      <EmptyState
        title="Add your first group"
        action={
          editable ? (
            <div className="flex flex-wrap justify-center gap-2">
              <Button
                type="button"
                className="min-h-11"
                onClick={() => {
                  setAddGroupOpen(true);
                }}
              >
                Add group
              </Button>
              <Button
                type="button"
                variant="outline"
                className="min-h-11"
                onClick={() => {
                  setLineDialog({});
                }}
              >
                Add line
              </Button>
            </div>
          ) : null
        }
      >
        {editable
          ? "Groups organize your lines, such as Demolition or Framing. Or add a line now and we'll put it in a group called General."
          : "This estimate has no lines yet."}
      </EmptyState>
    );
  } else {
    body = (
      <div className="flex flex-col gap-6">
        {view.groups.map((group, index) => {
          const lines = parts.byGroup.get(group.id) ?? [];
          return (
            <section key={group.id} aria-label={group.name} className="flex min-w-0 flex-col gap-3">
              <GroupHeader
                group={group}
                index={index}
                groupCount={view.groups.length}
                lineCount={groupSizes.get(group.id) ?? 0}
                editable={editable}
                actions={tracked}
                groupIds={groupIds}
                onAddLine={() => {
                  setLineDialog({ groupId: group.id, groupName: group.name });
                }}
              />
              {lines.length === 0 ? (
                <p className="text-sm text-muted-foreground">No lines in this group yet.</p>
              ) : (
                <ul className="flex flex-col gap-3">
                  {lines.map((line) => renderLine(line, lines))}
                </ul>
              )}
            </section>
          );
        })}
        {parts.optional.length > 0 ? (
          <CollapsibleList title="Optional items" count={parts.optional.length}>
            <ul className="flex flex-col gap-3">
              {parts.optional.map((line) => renderLine(line, parts.optional, true))}
            </ul>
          </CollapsibleList>
        ) : null}
        {parts.alternates.length > 0 ? (
          <CollapsibleList title="Alternates" count={parts.alternates.length}>
            <ul className="flex flex-col gap-3">
              {parts.alternates.map((line) => renderLine(line, parts.alternates, true))}
            </ul>
          </CollapsibleList>
        ) : null}
      </div>
    );
  }

  return (
    <div className="grid min-w-0 gap-4 md:grid-cols-[minmax(0,1fr)_20rem] md:items-start">
      <div className="flex min-w-0 flex-col gap-4">
        {editable && view.groups.length > 0 ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              className="min-h-11"
              onClick={() => {
                setAddGroupOpen(true);
              }}
            >
              <PlusIcon aria-hidden="true" className="size-4" />
              Add group
            </Button>
            {toolbar}
          </div>
        ) : editable ? (
          toolbar
        ) : null}
        {panelError ? (
          <p role="alert" className="text-sm text-destructive">
            {panelError}
          </p>
        ) : null}
        {body}
      </div>
      <TotalsPanel
        totals={view.totals}
        globalMarkupPct={view.globalMarkupPct}
        taxRatePct={view.taxRatePct}
        editable={editable}
        updating={pending > 0}
        onTaxRate={(value) => {
          setPanelError(null);
          void tracked.setTaxRate(value).catch((err: unknown) => {
            setPanelError(sheetErrorMessage(err));
          });
        }}
      />
      {editable ? (
        <>
          <AddGroupDialog open={addGroupOpen} onOpenChange={setAddGroupOpen} actions={tracked} />
          <AddLineDialog
            open={lineDialog !== null}
            onOpenChange={(open) => {
              if (!open) setLineDialog(null);
            }}
            groupId={lineDialog?.groupId}
            groupName={lineDialog?.groupName}
            actions={tracked}
          />
        </>
      ) : null}
    </div>
  );
}
