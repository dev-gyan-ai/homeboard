import {
  FileArchiveIcon,
  FileIcon,
  FileImageIcon,
  FileSpreadsheetIcon,
  FileTextIcon,
  PresentationIcon,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { FileOut } from "../types";

const BY_EXTENSION: Readonly<Record<string, LucideIcon>> = {
  xls: FileSpreadsheetIcon,
  xlsx: FileSpreadsheetIcon,
  csv: FileSpreadsheetIcon,
  ppt: PresentationIcon,
  pptx: PresentationIcon,
  zip: FileArchiveIcon,
};

/** The file's type icon (S1-011). S1-013 shows a thumbnail here for images when one exists. */
export function FileThumb({ file, size }: { file: FileOut; size: "row" | "grid" }) {
  const Icon =
    BY_EXTENSION[file.extension] ??
    (file.kind === "image" ? FileImageIcon : file.kind === "document" ? FileTextIcon : FileIcon);
  return (
    <span
      className={cn(
        "flex shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground",
        size === "row" ? "size-10" : "size-24",
      )}
    >
      <Icon aria-hidden="true" className={size === "row" ? "size-5" : "size-10"} />
    </span>
  );
}
