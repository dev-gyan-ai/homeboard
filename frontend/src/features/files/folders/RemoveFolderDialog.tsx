import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { folderActionError, useRemoveFolder, type FolderOut } from "./api";

/**
 * Remove an empty folder after confirmation (AC3). A folder with files or sub-folders is
 * refused by the server; its message ("Move or remove the files first.") shows here.
 */
export function RemoveFolderDialog({
  projectId,
  folder,
  open,
  onOpenChange,
  onRemoved,
}: {
  projectId: string;
  folder: FolderOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRemoved?: () => void;
}) {
  const remove = useRemoveFolder(projectId, folder.id);
  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) remove.reset();
        onOpenChange(next);
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="break-words">Remove {folder.name}?</AlertDialogTitle>
          <AlertDialogDescription>
            Only an empty folder can be removed. Your files are never deleted by this.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {remove.isError ? (
          <Alert variant="destructive">
            <AlertDescription>
              {folderActionError(remove.error, "remove the folder")}
            </AlertDescription>
          </Alert>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          {/* A plain button: the dialog stays open until the server confirms the removal. */}
          <Button
            variant="destructive"
            disabled={remove.isPending}
            aria-busy={remove.isPending}
            onClick={() => {
              remove.mutate(undefined, {
                onSuccess: () => {
                  toast.success(`${folder.name} removed.`);
                  onRemoved?.();
                  onOpenChange(false);
                },
              });
            }}
          >
            {remove.isPending ? "Removing…" : "Remove"}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
