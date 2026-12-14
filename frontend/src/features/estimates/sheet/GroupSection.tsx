import { useState, type ReactNode } from "react";
import { ArrowDownIcon, ArrowUpIcon, MoreVerticalIcon } from "lucide-react";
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatMoney } from "@/lib/money";
import type { SheetActions } from "./actions";
import { sheetErrorMessage } from "./errors";
import type { SheetGroup } from "./types";

/**
 * A group's header: name, cost and price subtotals (the server's), reorder, rename, delete
 * and Add line. Deleting a group that has lines asks first (AC2). Read-only: name and
 * subtotals only.
 */
export function GroupHeader({
  group,
  index,
  groupCount,
  lineCount,
  editable,
  actions,
  groupIds,
  onAddLine,
}: {
  group: SheetGroup;
  index: number;
  groupCount: number;
  lineCount: number;
  editable: boolean;
  actions: SheetActions;
  groupIds: readonly string[];
  onAddLine: () => void;
}) {
  const [renaming, setRenaming] = useState(false);
  const [name, setName] = useState(group.name);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(task: () => Promise<void>): Promise<boolean> {
    setError(null);
    try {
      await task();
      return true;
    } catch (err) {
      setError(sheetErrorMessage(err));
      return false;
    }
  }

  function move(offset: -1 | 1) {
    const ids = [...groupIds];
    const target = index + offset;
    const [moved] = ids.splice(index, 1);
    if (moved === undefined) return;
    ids.splice(target, 0, moved);
    void run(() => actions.reorderGroups(ids));
  }

  async function saveName() {
    const text = name.trim();
    if (text === "" || text.length > 120) {
      setError(text === "" ? "Enter a group name" : "Use at most 120 characters");
      return;
    }
    if (text === group.name) {
      setRenaming(false);
      return;
    }
    if (await run(() => actions.renameGroup(group.id, text))) setRenaming(false);
  }

  const subtotals: ReactNode = (
    <p className="text-sm text-muted-foreground">
      {`Cost ${formatMoney(group.totals.cost)} · Price ${formatMoney(group.totals.price)}`}
    </p>
  );

  if (!editable) {
    return (
      <div className="flex min-w-0 flex-col gap-0.5">
        <h2 className="text-lg font-semibold [overflow-wrap:anywhere]">{group.name}</h2>
        {subtotals}
      </div>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-start justify-between gap-2">
        {renaming ? (
          <form
            className="flex min-w-0 flex-1 flex-col gap-1.5"
            onSubmit={(event) => {
              event.preventDefault();
              void saveName();
            }}
          >
            <Label htmlFor={`group-name-${group.id}`}>Group name</Label>
            <div className="flex gap-2">
              <Input
                id={`group-name-${group.id}`}
                value={name}
                maxLength={120}
                autoComplete="off"
                autoFocus
                onChange={(event) => {
                  setName(event.target.value);
                }}
              />
              <Button type="submit" className="min-h-11">
                Save
              </Button>
              <Button
                type="button"
                variant="outline"
                className="min-h-11"
                onClick={() => {
                  setRenaming(false);
                  setName(group.name);
                  setError(null);
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <div className="flex min-w-0 flex-col gap-0.5">
            <h2 className="text-lg font-semibold [overflow-wrap:anywhere]">{group.name}</h2>
            {subtotals}
          </div>
        )}
        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-11"
            aria-label={`Move group ${group.name} up`}
            disabled={index === 0}
            onClick={() => {
              move(-1);
            }}
          >
            <ArrowUpIcon aria-hidden="true" className="size-4" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-11"
            aria-label={`Move group ${group.name} down`}
            disabled={index === groupCount - 1}
            onClick={() => {
              move(1);
            }}
          >
            <ArrowDownIcon aria-hidden="true" className="size-4" />
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-11"
                aria-label={`Group actions for ${group.name}`}
              >
                <MoreVerticalIcon aria-hidden="true" className="size-4" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem
                className="min-h-11"
                onSelect={() => {
                  setName(group.name);
                  setRenaming(true);
                }}
              >
                Rename
              </DropdownMenuItem>
              <DropdownMenuItem
                className="min-h-11 text-destructive"
                onSelect={() => {
                  if (lineCount === 0) void run(() => actions.deleteGroup(group.id));
                  else setConfirming(true);
                }}
              >
                Delete group
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
      <div>
        <Button type="button" variant="outline" className="min-h-11" onClick={onAddLine}>
          {`Add line to ${group.name}`}
        </Button>
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle className="[overflow-wrap:anywhere]">{`Delete ${group.name}?`}</AlertDialogTitle>
            <AlertDialogDescription>
              {`This also deletes its ${String(lineCount)} ${lineCount === 1 ? "line" : "lines"}. This can't be undone.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="min-h-11">Cancel</AlertDialogCancel>
            <Button
              type="button"
              variant="destructive"
              className="min-h-11"
              onClick={() => {
                void run(() => actions.deleteGroup(group.id)).then((ok) => {
                  if (ok) setConfirming(false);
                });
              }}
            >
              Delete group
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
