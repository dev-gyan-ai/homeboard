import { useCallback, useMemo, useState, type ReactNode } from "react";
import type { FileOut } from "../types";
import { FileOpenerContext, type FileOpener } from "./fileOpener";
import { FileViewer } from "./FileViewer";

type Opened = {
  file: FileOut;
  siblings: readonly FileOut[];
  /** The control that opened the viewer: focus returns to it on close (S1-013 AC12). */
  opener: HTMLElement | null;
};

/**
 * Opens a file in the in-app viewer (S1-013): images with Previous/Next across `siblings`, PDFs
 * with paging and zoom, anything else as an icon and a Download button. The `useFileOpener()`
 * contract is S1-011's.
 */
export function FileOpenerProvider({ children }: { children: ReactNode }) {
  const [opened, setOpened] = useState<Opened | null>(null);
  const open = useCallback((file: FileOut, siblings: readonly FileOut[] = [file]) => {
    const active = document.activeElement;
    setOpened({ file, siblings, opener: active instanceof HTMLElement ? active : null });
  }, []);
  const value = useMemo<FileOpener>(() => ({ open }), [open]);

  const restoreFocus = () => {
    if (!opened) return;
    const target =
      opened.opener?.isConnected && opened.opener !== document.body
        ? opened.opener
        : document.querySelector<HTMLElement>(`[data-file-id="${opened.file.id}"]`);
    target?.focus();
  };

  return (
    <FileOpenerContext.Provider value={value}>
      {children}
      {opened ? (
        <FileViewer
          // A new open always starts from its own file.
          key={opened.file.id}
          file={opened.file}
          siblings={opened.siblings}
          restoreFocus={restoreFocus}
          onClose={() => {
            setOpened(null);
          }}
        />
      ) : null}
    </FileOpenerContext.Provider>
  );
}
