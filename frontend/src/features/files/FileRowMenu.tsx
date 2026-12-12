import {
  DownloadIcon,
  EllipsisVerticalIcon,
  ExternalLinkIcon,
  PencilIcon,
  Trash2Icon,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { fileActionError, getDownloadLink, useOrgId } from "./api";
import { startDownload } from "./browser";
import { FileRowMenuExtras } from "./folders/FileRowMenuExtras";
import { useFileOpener } from "./media/fileOpener";
import { RemoveFileDialog } from "./RemoveFileDialog";
import { RenameFileDialog } from "./RenameFileDialog";
import type { FileOut } from "./types";

/** Asks for a short-lived attachment link and hands it to the browser (AC5). */
function useDownload(file: FileOut) {
  const orgId = useOrgId();
  return () => {
    getDownloadLink(orgId, file.id, false).then(
      (link) => {
        startDownload(link.url);
      },
      (err: unknown) => {
        toast.error(fileActionError(err, "download"));
      },
    );
  };
}

/** A file's actions: Open, Download, Rename, Remove (with confirmation), then S1-012's extras. */
export function FileRowMenu({ file, siblings }: { file: FileOut; siblings: readonly FileOut[] }) {
  const opener = useFileOpener();
  const download = useDownload(file);
  const canManage = usePermission(PERM.FILES_MANAGE);
  const [dialog, setDialog] = useState<"rename" | "remove" | null>(null);

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon" aria-label={`Actions for ${file.name}`}>
            <EllipsisVerticalIcon aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem
            onSelect={() => {
              opener.open(file, siblings);
            }}
          >
            <ExternalLinkIcon aria-hidden="true" />
            Open
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={download}>
            <DownloadIcon aria-hidden="true" />
            Download
          </DropdownMenuItem>
          {canManage ? (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                onSelect={() => {
                  setDialog("rename");
                }}
              >
                <PencilIcon aria-hidden="true" />
                Rename
              </DropdownMenuItem>
              <DropdownMenuItem
                className="text-destructive focus:text-destructive"
                onSelect={() => {
                  setDialog("remove");
                }}
              >
                <Trash2Icon aria-hidden="true" />
                Remove
              </DropdownMenuItem>
            </>
          ) : null}
          <FileRowMenuExtras file={file} />
        </DropdownMenuContent>
      </DropdownMenu>
      {canManage ? (
        <>
          <RenameFileDialog
            file={file}
            open={dialog === "rename"}
            onOpenChange={(open) => {
              setDialog(open ? "rename" : null);
            }}
          />
          <RemoveFileDialog
            file={file}
            open={dialog === "remove"}
            onOpenChange={(open) => {
              setDialog(open ? "remove" : null);
            }}
          />
        </>
      ) : null}
    </>
  );
}
