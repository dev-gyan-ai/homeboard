import { EllipsisVerticalIcon, PencilIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { folderActionError, useUpdateFolder, type FolderOut } from "./api";
import { RemoveFolderDialog } from "./RemoveFolderDialog";
import { RenameFolderDialog } from "./RenameFolderDialog";
import { ShareFolderDialog } from "./ShareFolderDialog";
import type { Audience } from "./api";

/** A folder's actions: Rename, Share with client, Share with subs, Remove (AC3, AC5, AC7). */
export function FolderMenu({
  projectId,
  folder,
  onRemoved,
}: {
  projectId: string;
  folder: FolderOut;
  onRemoved?: () => void;
}) {
  const update = useUpdateFolder(projectId, folder.id);
  const [dialog, setDialog] = useState<"rename" | "remove" | null>(null);
  const [sharing, setSharing] = useState<Audience | null>(null);

  const setFlag = (audience: Audience, on: boolean) => {
    if (on) {
      setSharing(audience); // turning on is confirmed first, with the impact
      return;
    }
    update.mutate(
      audience === "client" ? { visible_to_client: false } : { visible_to_subs: false },
      {
        onError: (err) => {
          toast.error(folderActionError(err, "change sharing"));
        },
      },
    );
  };

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            className="size-11"
            aria-label={`Actions for folder ${folder.name}`}
          >
            <EllipsisVerticalIcon aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem
            onSelect={() => {
              setDialog("rename");
            }}
          >
            <PencilIcon aria-hidden="true" />
            Rename
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuCheckboxItem
            checked={folder.visible_to_client}
            onCheckedChange={(on) => {
              setFlag("client", on);
            }}
          >
            Share with client
          </DropdownMenuCheckboxItem>
          <DropdownMenuCheckboxItem
            checked={folder.visible_to_subs}
            onCheckedChange={(on) => {
              setFlag("sub", on);
            }}
          >
            Share with subs
          </DropdownMenuCheckboxItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            className="text-destructive focus:text-destructive"
            onSelect={() => {
              setDialog("remove");
            }}
          >
            <Trash2Icon aria-hidden="true" />
            Remove
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <RenameFolderDialog
        projectId={projectId}
        folder={folder}
        open={dialog === "rename"}
        onOpenChange={(open) => {
          setDialog(open ? "rename" : null);
        }}
      />
      <RemoveFolderDialog
        projectId={projectId}
        folder={folder}
        open={dialog === "remove"}
        onOpenChange={(open) => {
          setDialog(open ? "remove" : null);
        }}
        {...(onRemoved ? { onRemoved } : {})}
      />
      <ShareFolderDialog
        projectId={projectId}
        folder={folder}
        audience={sharing}
        onOpenChange={(open) => {
          if (!open) setSharing(null);
        }}
      />
    </>
  );
}
