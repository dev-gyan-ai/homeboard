import { FolderInputIcon } from "lucide-react";
import { toast } from "sonner";
import {
  DropdownMenuCheckboxItem,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import type { FileOut } from "../types";
import { folderActionError, useSetFileSharing } from "./api";
import { openMoveSheet } from "./moveSheetStore";

/**
 * Extra items in a file's menu (S1-012): "Move to…" (AC4), and "Share with client" / "Share with
 * subs" checkboxes (AC5). A flag is saved at once; the menu stays open so both can be set.
 */
export function FileRowMenuExtras({ file }: { file: FileOut }) {
  const canManage = usePermission(PERM.FILES_MANAGE);
  const sharing = useSetFileSharing(file);
  if (!canManage) return null;

  const set = (change: { visible_to_client?: boolean; visible_to_subs?: boolean }) => {
    sharing.mutate(change, {
      onError: (err) => {
        toast.error(folderActionError(err, "change sharing"));
      },
    });
  };

  return (
    <>
      <DropdownMenuSeparator />
      <DropdownMenuItem
        onSelect={() => {
          openMoveSheet(file);
        }}
      >
        <FolderInputIcon aria-hidden="true" />
        Move to…
      </DropdownMenuItem>
      <DropdownMenuCheckboxItem
        checked={file.visible_to_client}
        onSelect={(event) => {
          event.preventDefault();
        }}
        onCheckedChange={(on) => {
          set({ visible_to_client: on });
        }}
      >
        Share with client
      </DropdownMenuCheckboxItem>
      <DropdownMenuCheckboxItem
        checked={file.visible_to_subs}
        onSelect={(event) => {
          event.preventDefault();
        }}
        onCheckedChange={(on) => {
          set({ visible_to_subs: on });
        }}
      >
        Share with subs
      </DropdownMenuCheckboxItem>
    </>
  );
}
