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
import { fileActionError, useRemoveFile } from "./api";
import type { FileOut } from "./types";

/** Remove a file after confirmation (AC6): hidden from lists, the stored copy is kept. */
export function RemoveFileDialog({
  file,
  open,
  onOpenChange,
}: {
  file: FileOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const remove = useRemoveFile(file);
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
          <AlertDialogTitle className="break-words">Remove {file.name}?</AlertDialogTitle>
          <AlertDialogDescription>You can ask support to recover it.</AlertDialogDescription>
        </AlertDialogHeader>
        {remove.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{fileActionError(remove.error, "remove")}</AlertDescription>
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
                  toast.success(`${file.name} removed.`);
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
