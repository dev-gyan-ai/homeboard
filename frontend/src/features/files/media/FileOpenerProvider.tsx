import { useMemo, type ReactNode } from "react";
import { toast } from "sonner";
import { fileActionError, getDownloadLink, useOrgId } from "../api";
import { openBlankTab } from "../browser";
import { FileOpenerContext, type FileOpener } from "./fileOpener";

/**
 * Opens a file in a new tab through a short-lived inline link (S1-011 AC5). PDFs and safe
 * images show in the browser; the server sends every other type as a download. S1-013 replaces
 * this with a previewer; the `useFileOpener()` contract stays.
 */
export function FileOpenerProvider({ children }: { children: ReactNode }) {
  const orgId = useOrgId();
  const value = useMemo<FileOpener>(
    () => ({
      open: (file) => {
        const tab = openBlankTab();
        if (!tab) {
          toast.error("Your browser blocked the new tab. Use Download instead.");
          return;
        }
        getDownloadLink(orgId, file.id, true).then(
          (link) => {
            tab.show(link.url);
          },
          (err: unknown) => {
            tab.close();
            toast.error(fileActionError(err, "open"));
          },
        );
      },
    }),
    [orgId],
  );
  return <FileOpenerContext.Provider value={value}>{children}</FileOpenerContext.Provider>;
}
