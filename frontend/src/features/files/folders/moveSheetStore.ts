import { useSyncExternalStore } from "react";
import type { FileOut } from "../types";

/**
 * Which file's "Move to…" sheet is open. A file's menu closes (and unmounts its items) when an
 * item is chosen, so the sheet can't live inside it: the menu item sets the target here, and
 * `MoveToSheetHost` (always mounted with the folder navigation) shows the sheet.
 */
let target: FileOut | null = null;
const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) listener();
}

export function openMoveSheet(file: FileOut): void {
  target = file;
  emit();
}

export function closeMoveSheet(): void {
  target = null;
  emit();
}

export function useMoveSheetTarget(): FileOut | null {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    () => target,
    () => null,
  );
}
