import { useQueryClient } from "@tanstack/react-query";
import {
  FileArchiveIcon,
  FileIcon,
  FileImageIcon,
  FileSpreadsheetIcon,
  FileTextIcon,
  PresentationIcon,
  type LucideIcon,
} from "lucide-react";
import { useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { filesKeys, useOrgId } from "../api";
import type { FileOut } from "../types";
import { mediaKeys } from "./api";

const BY_EXTENSION: Readonly<Record<string, LucideIcon>> = {
  xls: FileSpreadsheetIcon,
  xlsx: FileSpreadsheetIcon,
  csv: FileSpreadsheetIcon,
  ppt: PresentationIcon,
  pptx: PresentationIcon,
  zip: FileArchiveIcon,
};
const BY_KIND: Readonly<Record<FileOut["kind"], LucideIcon>> = {
  image: FileImageIcon,
  document: FileTextIcon,
  other: FileIcon,
};

/**
 * A file's thumbnail (S1-013 AC1). `ready` shows the small picture; `pending` a neutral
 * placeholder (the file is still usable); `failed` and `none` show the type icon. A link that
 * expired makes the image fail once: the owning lists are refetched for fresh links, and only a
 * second failure falls back to the icon. `row` is a 40 px box; `grid` fills a square cell.
 */
export function FileThumb({ file, size }: { file: FileOut; size: "row" | "grid" }) {
  const orgId = useOrgId();
  const queryClient = useQueryClient();
  const retried = useRef(false);
  const [brokenUrl, setBrokenUrl] = useState<string | null>(null);
  const url = file.media.thumbnail_url;
  const box = cn(
    "flex shrink-0 items-center justify-center overflow-hidden rounded-md bg-muted text-muted-foreground",
    size === "row" ? "size-10" : "relative aspect-square w-full",
  );

  if (file.media.status === "ready" && url && url !== brokenUrl) {
    return (
      <span className={box}>
        <img
          src={url}
          alt={file.name}
          loading="lazy"
          decoding="async"
          className="size-full object-cover"
          onError={() => {
            if (retried.current) {
              setBrokenUrl(url);
              return;
            }
            retried.current = true;
            void queryClient.invalidateQueries({
              queryKey: filesKeys.project(orgId, file.project_id),
            });
            void queryClient.invalidateQueries({
              queryKey: mediaKeys.photosOfProject(orgId, file.project_id),
            });
          }}
        />
      </span>
    );
  }
  if (file.media.status === "pending") {
    return <span aria-hidden="true" className={cn(box, "animate-pulse")} data-thumb="pending" />;
  }
  const Icon = BY_EXTENSION[file.extension] ?? BY_KIND[file.kind];
  return (
    <span className={box} data-thumb={file.media.status === "ready" ? "broken" : "none"}>
      <Icon aria-hidden="true" className={size === "row" ? "size-5" : "size-1/3"} />
      {file.kind === "image" && size === "grid" ? (
        <span className="absolute bottom-1 text-[10px] leading-none">No preview</span>
      ) : null}
    </span>
  );
}

/** The type icon as an element (decorative). */
export function FileTypeIcon({ file, className }: { file: FileOut; className?: string }) {
  const Icon = BY_EXTENSION[file.extension] ?? BY_KIND[file.kind];
  return <Icon aria-hidden="true" className={className} />;
}
