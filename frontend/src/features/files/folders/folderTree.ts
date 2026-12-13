import type { FolderOut } from "./api";

export const MAX_FOLDER_DEPTH = 3;
export const MAX_FOLDER_NAME = 80;
export const TOO_DEEP_MESSAGE = "Folders can be at most 3 levels deep.";
export const NOT_EMPTY_MESSAGE = "Move or remove the files first.";

/** The folders directly under `parentId` (`null`: the top level), in server order. */
export function childrenOf(folders: readonly FolderOut[], parentId: string | null): FolderOut[] {
  return folders.filter((f) => f.parent_id === parentId);
}

/** The folder and its ancestors, top first (empty if the id is unknown). */
export function pathTo(folders: readonly FolderOut[], folderId: string | undefined): FolderOut[] {
  const byId = new Map(folders.map((f) => [f.id, f]));
  const path: FolderOut[] = [];
  let current = folderId === undefined ? undefined : byId.get(folderId);
  while (current && path.length < MAX_FOLDER_DEPTH) {
    path.unshift(current);
    current = current.parent_id === null ? undefined : byId.get(current.parent_id);
  }
  return path;
}

/** A folder tree row for lists that show every level (the "Move to" sheet, the desktop tree). */
export type FolderRow = { folder: FolderOut; level: number };

/** Every folder in tree order (parents before their children), with its nesting level. */
export function flatten(folders: readonly FolderOut[]): FolderRow[] {
  const rows: FolderRow[] = [];
  const walk = (parentId: string | null, level: number) => {
    for (const folder of childrenOf(folders, parentId)) {
      rows.push({ folder, level });
      if (level < MAX_FOLDER_DEPTH) walk(folder.id, level + 1);
    }
  };
  walk(null, 0);
  return rows;
}
