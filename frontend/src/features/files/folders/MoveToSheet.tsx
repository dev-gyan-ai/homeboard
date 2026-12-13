import { useEffect } from "react";
import { FolderIcon, FolderOpenIcon } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import type { FileOut } from "../types";
import { folderActionError, useFolders, useMoveFile } from "./api";
import { flatten } from "./folderTree";
import { closeMoveSheet, useMoveSheetTarget } from "./moveSheetStore";

/** Shows the "Move to…" sheet for the file whose menu asked for it. */
export function MoveToSheetHost({ projectId }: { projectId: string }) {
  const file = useMoveSheetTarget();
  // Leaving the Files tab (or the project) drops a sheet that was open.
  useEffect(() => closeMoveSheet, []);
  if (!file || file.project_id !== projectId) return null;
  return <MoveToSheet key={file.id} file={file} />;
}

/**
 * "Move to…" (AC4): a bottom sheet with the folder tree as 44 px rows plus an Unfiled choice;
 * works with a thumb, no drag needed.
 */
export function MoveToSheet({ file }: { file: FileOut }) {
  const folders = useFolders(file.project_id);
  const move = useMoveFile(file.project_id);
  const rows = flatten(folders.data ?? []);

  const moveTo = (folderId: string | null, label: string) => {
    move.mutate(
      { fileId: file.id, folderId },
      {
        onSuccess: () => {
          toast.success(`${file.name} moved to ${label}.`);
          closeMoveSheet();
        },
      },
    );
  };

  return (
    <Sheet
      open
      onOpenChange={(open) => {
        if (!open) closeMoveSheet();
      }}
    >
      <SheetContent side="bottom">
        <SheetHeader>
          <SheetTitle className="break-words">Move {file.name}</SheetTitle>
          <SheetDescription>Choose a folder.</SheetDescription>
        </SheetHeader>
        {move.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{folderActionError(move.error, "move the file")}</AlertDescription>
          </Alert>
        ) : null}
        {folders.isPending ? (
          <p className="text-sm text-muted-foreground">Loading folders…</p>
        ) : null}
        {folders.isError ? (
          <p className="text-sm text-destructive">Couldn&apos;t load the folders.</p>
        ) : null}
        <ul aria-label="Folders" className="flex min-w-0 flex-col">
          <li>
            <MoveRow
              label="Unfiled"
              level={0}
              current={file.folder_id === null}
              disabled={move.isPending}
              icon="open"
              onChoose={() => {
                moveTo(null, "Unfiled");
              }}
            />
          </li>
          {rows.map(({ folder, level }) => (
            <li key={folder.id}>
              <MoveRow
                label={folder.name}
                level={level + 1}
                current={file.folder_id === folder.id}
                disabled={move.isPending}
                icon="closed"
                onChoose={() => {
                  moveTo(folder.id, folder.name);
                }}
              />
            </li>
          ))}
        </ul>
      </SheetContent>
    </Sheet>
  );
}

function MoveRow({
  label,
  level,
  current,
  disabled,
  icon,
  onChoose,
}: {
  label: string;
  level: number;
  current: boolean;
  disabled: boolean;
  icon: "open" | "closed";
  onChoose: () => void;
}) {
  const Icon = icon === "open" ? FolderOpenIcon : FolderIcon;
  return (
    <Button
      type="button"
      variant="ghost"
      className="h-11 min-h-11 w-full min-w-0 justify-start gap-2 px-3"
      style={{ paddingLeft: `${String(0.75 + level * 1.25)}rem` }}
      disabled={disabled || current}
      aria-current={current ? "true" : undefined}
      onClick={onChoose}
    >
      <Icon aria-hidden="true" />
      <span className="min-w-0 truncate">{label}</span>
      {current ? <span className="ml-auto text-xs text-muted-foreground">Current</span> : null}
    </Button>
  );
}
