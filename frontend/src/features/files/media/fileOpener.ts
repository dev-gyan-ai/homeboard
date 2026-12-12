import { createContext, useContext } from "react";
import type { FileOut } from "../types";

export type FileOpener = {
  /** Opens `file` (S1-013 may show a viewer that pages through `siblings`). */
  open: (file: FileOut, siblings?: readonly FileOut[]) => void;
};

export const FileOpenerContext = createContext<FileOpener | null>(null);

export function useFileOpener(): FileOpener {
  const opener = useContext(FileOpenerContext);
  if (!opener) throw new Error("useFileOpener must be used inside FileOpenerProvider.");
  return opener;
}
