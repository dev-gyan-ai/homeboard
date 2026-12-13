import {
  ChevronDownIcon,
  ChevronRightIcon,
  FolderIcon,
  FolderOpenIcon,
  FolderPlusIcon,
} from "lucide-react";
import { useEffect, useState, type DragEvent } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { DESKTOP_QUERY, useMediaQuery } from "@/lib/useMediaQuery";
import { FILE_DRAG_TYPE } from "../dragTypes";
import { useSetFilesSearch } from "../filesSearch";
import { SharingBadges } from "../sharing/SharingBadges";
import { folderActionError, useFolders, useMoveFile, type FolderOut } from "./api";
import { CreateFolderDialog } from "./CreateFolderDialog";
import { childrenOf, MAX_FOLDER_DEPTH, pathTo, TOO_DEEP_MESSAGE } from "./folderTree";
import { FolderMenu } from "./FolderMenu";
import { MoveToSheetHost } from "./MoveToSheet";

export type FolderNavProps = { projectId: string; folderId: string | undefined };

/**
 * Folder navigation above the file list (S1-012). A breadcrumb always lets the user get back to
 * the top (AC12). From `md` up a tree of folders (3 levels, each a drop target for dragged
 * files); on a phone the child folders of the current folder as 44 px rows (AC11). The chosen
 * folder lives in the URL (`?folder=`), so the list, uploads and reloads all follow it.
 */
export function FolderNav({ projectId, folderId }: FolderNavProps) {
  const folders = useFolders(projectId);
  const setSearch = useSetFilesSearch();
  const desktop = useMediaQuery(DESKTOP_QUERY);
  const [creating, setCreating] = useState(false);
  const all = folders.data;

  // A folder that is gone (removed here or elsewhere): back to the top instead of an empty list.
  const unknownFolder =
    all !== undefined && folderId !== undefined && !all.some((f) => f.id === folderId);
  useEffect(() => {
    if (unknownFolder) setSearch({ folder: undefined });
  }, [unknownFolder, setSearch]);

  if (folders.isPending) {
    return <Skeleton aria-hidden="true" className="h-11 w-full rounded-xl" />;
  }
  if (folders.isError || all === undefined) {
    return (
      <p className="flex min-w-0 flex-wrap items-center gap-2 text-sm text-muted-foreground">
        Couldn&apos;t load folders.
        <Button type="button" variant="outline" onClick={() => void folders.refetch()}>
          Retry folders
        </Button>
      </p>
    );
  }

  const path = pathTo(all, unknownFolder ? undefined : folderId);
  const current = path.at(-1);
  const select = (id: string | undefined) => {
    setSearch({ folder: id });
  };
  const canNest = current === undefined || current.depth < MAX_FOLDER_DEPTH;

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <Breadcrumb path={path} onSelect={select} />
        <div className="flex flex-col items-end gap-1">
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            disabled={!canNest}
            aria-describedby={canNest ? undefined : "folder-depth-hint"}
            onClick={() => {
              setCreating(true);
            }}
          >
            <FolderPlusIcon aria-hidden="true" />
            New folder
          </Button>
          {canNest ? null : (
            <p id="folder-depth-hint" className="text-xs text-muted-foreground">
              {TOO_DEEP_MESSAGE}
            </p>
          )}
        </div>
      </div>
      {desktop ? (
        <FolderTree projectId={projectId} folders={all} selected={current} onSelect={select} />
      ) : (
        <FolderList projectId={projectId} folders={all} parent={current} onSelect={select} />
      )}
      <CreateFolderDialog
        projectId={projectId}
        parent={current ?? null}
        open={creating}
        onOpenChange={setCreating}
      />
      <MoveToSheetHost projectId={projectId} />
    </div>
  );
}

function Breadcrumb({
  path,
  onSelect,
}: {
  path: readonly FolderOut[];
  onSelect: (id: string | undefined) => void;
}) {
  const crumb = "inline-flex min-h-11 items-center rounded-md px-2 text-sm";
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 flex-wrap items-center">
        <li className="flex items-center">
          {path.length === 0 ? (
            <span aria-current="page" className={cn(crumb, "font-medium")}>
              Files
            </span>
          ) : (
            <button
              type="button"
              className={cn(crumb, "text-primary hover:underline")}
              onClick={() => {
                onSelect(undefined);
              }}
            >
              Files
            </button>
          )}
        </li>
        {path.map((folder, index) => (
          <li key={folder.id} className="flex min-w-0 items-center">
            <ChevronRightIcon
              aria-hidden="true"
              className="size-4 shrink-0 text-muted-foreground"
            />
            {index === path.length - 1 ? (
              <span aria-current="page" className={cn(crumb, "min-w-0 truncate font-medium")}>
                {folder.name}
              </span>
            ) : (
              <button
                type="button"
                className={cn(crumb, "min-w-0 truncate text-primary hover:underline")}
                onClick={() => {
                  onSelect(folder.id);
                }}
              >
                {folder.name}
              </button>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

function countLabel(folder: FolderOut): string {
  return `${String(folder.file_count)} ${folder.file_count === 1 ? "file" : "files"}`;
}

// --- Phone: the child folders of the current folder ----------------------------------------------

function FolderList({
  projectId,
  folders,
  parent,
  onSelect,
}: {
  projectId: string;
  folders: readonly FolderOut[];
  parent: FolderOut | undefined;
  onSelect: (id: string | undefined) => void;
}) {
  const children = childrenOf(folders, parent?.id ?? null);
  if (children.length === 0) return null;
  return (
    <ul aria-label="Folders" className="flex min-w-0 flex-col gap-2">
      {children.map((folder) => (
        <li
          key={folder.id}
          className="flex min-h-11 min-w-0 items-center gap-1 rounded-xl border pl-3"
        >
          <button
            type="button"
            className="flex min-h-11 min-w-0 flex-1 items-center gap-2 rounded-md text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
            onClick={() => {
              onSelect(folder.id);
            }}
          >
            <FolderIcon aria-hidden="true" className="size-5 shrink-0 text-muted-foreground" />
            <span className="min-w-0 truncate font-medium">{folder.name}</span>
            <span className="shrink-0 text-sm text-muted-foreground">{countLabel(folder)}</span>
            <SharingBadges
              visibleToClient={folder.visible_to_client}
              visibleToSubs={folder.visible_to_subs}
            />
          </button>
          <FolderMenu projectId={projectId} folder={folder} />
        </li>
      ))}
    </ul>
  );
}

// --- Desktop: the whole tree, each folder a drop target ---------------------------------------

function FolderTree({
  projectId,
  folders,
  selected,
  onSelect,
}: {
  projectId: string;
  folders: readonly FolderOut[];
  selected: FolderOut | undefined;
  onSelect: (id: string | undefined) => void;
}) {
  const move = useMoveFile(projectId);
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const [over, setOver] = useState<string | null>(null);
  const ancestors = new Set(pathTo(folders, selected?.id).map((f) => f.id));

  const dropProps = (key: string, folderId: string | null, label: string) => ({
    onDragOver: (event: DragEvent) => {
      if (!event.dataTransfer.types.includes(FILE_DRAG_TYPE)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      setOver(key);
    },
    onDragLeave: () => {
      setOver((now) => (now === key ? null : now));
    },
    onDrop: (event: DragEvent) => {
      const fileId = event.dataTransfer.getData(FILE_DRAG_TYPE);
      setOver(null);
      if (!fileId) return;
      event.preventDefault();
      move.mutate(
        { fileId, folderId },
        {
          onSuccess: () => {
            toast.success(`Moved to ${label}.`);
          },
          onError: (err) => {
            toast.error(folderActionError(err, "move the file"));
          },
        },
      );
    },
  });

  const renderLevel = (parentId: string | null) => {
    const children = childrenOf(folders, parentId);
    if (children.length === 0) return null;
    return (
      <ul className={cn("flex min-w-0 flex-col", parentId !== null && "ml-5")}>
        {children.map((folder) => {
          const hasChildren = folder.child_count > 0;
          const open = expanded.has(folder.id) || ancestors.has(folder.id);
          const isSelected = selected?.id === folder.id;
          return (
            <li key={folder.id} className="min-w-0">
              <div
                className={cn(
                  "flex min-h-10 min-w-0 items-center rounded-md",
                  isSelected && "bg-accent",
                  over === folder.id && "ring-2 ring-ring",
                )}
                {...dropProps(folder.id, folder.id, folder.name)}
              >
                {hasChildren ? (
                  <button
                    type="button"
                    className="inline-flex size-8 shrink-0 items-center justify-center rounded-md hover:bg-accent"
                    aria-label={`${open ? "Collapse" : "Expand"} ${folder.name}`}
                    aria-expanded={open}
                    onClick={() => {
                      setExpanded((now) => {
                        const next = new Set(now);
                        if (open) next.delete(folder.id);
                        else next.add(folder.id);
                        return next;
                      });
                    }}
                  >
                    {open ? (
                      <ChevronDownIcon aria-hidden="true" className="size-4" />
                    ) : (
                      <ChevronRightIcon aria-hidden="true" className="size-4" />
                    )}
                  </button>
                ) : (
                  <span aria-hidden="true" className="size-8 shrink-0" />
                )}
                <button
                  type="button"
                  className="flex min-h-10 min-w-0 flex-1 items-center gap-2 rounded-md pr-2 text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                  aria-current={isSelected ? "true" : undefined}
                  onClick={() => {
                    onSelect(folder.id);
                  }}
                >
                  {isSelected ? (
                    <FolderOpenIcon aria-hidden="true" className="size-4 shrink-0" />
                  ) : (
                    <FolderIcon aria-hidden="true" className="size-4 shrink-0" />
                  )}
                  <span className="min-w-0 truncate">{folder.name}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {countLabel(folder)}
                  </span>
                  <SharingBadges
                    visibleToClient={folder.visible_to_client}
                    visibleToSubs={folder.visible_to_subs}
                  />
                </button>
                <FolderMenu projectId={projectId} folder={folder} />
              </div>
              {open ? renderLevel(folder.id) : null}
            </li>
          );
        })}
      </ul>
    );
  };

  return (
    <nav aria-label="Folders" className="min-w-0 rounded-xl border p-2">
      <div
        className={cn(
          "flex min-h-10 min-w-0 items-center rounded-md",
          selected === undefined && "bg-accent",
          over === "unfiled" && "ring-2 ring-ring",
        )}
        {...dropProps("unfiled", null, "Unfiled")}
      >
        <span aria-hidden="true" className="size-8 shrink-0" />
        <button
          type="button"
          className="flex min-h-10 min-w-0 flex-1 items-center gap-2 rounded-md pr-2 text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          aria-current={selected === undefined ? "true" : undefined}
          onClick={() => {
            onSelect(undefined);
          }}
        >
          <FolderOpenIcon aria-hidden="true" className="size-4 shrink-0" />
          Unfiled
        </button>
      </div>
      {renderLevel(null)}
    </nav>
  );
}
