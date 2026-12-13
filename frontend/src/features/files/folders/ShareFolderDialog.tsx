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
import {
  folderActionError,
  useShareImpact,
  useUpdateFolder,
  type Audience,
  type FolderOut,
} from "./api";
import { AUDIENCE_LABEL, impactMessage } from "./folderText";

/**
 * Confirm turning "Share with client" or "Share with subs" on for a folder (AC7). It states how
 * many files inside are marked shared, so the effect is clear before anything changes.
 */
export function ShareFolderDialog({
  projectId,
  folder,
  audience,
  onOpenChange,
}: {
  projectId: string;
  folder: FolderOut;
  /** The audience being turned on; `null` keeps the dialog closed. */
  audience: Audience | null;
  onOpenChange: (open: boolean) => void;
}) {
  const open = audience !== null;
  const shown: Audience = audience ?? "client";
  const impact = useShareImpact(folder.id, shown, open);
  const update = useUpdateFolder(projectId, folder.id);
  const who = AUDIENCE_LABEL[shown];
  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) update.reset();
        onOpenChange(next);
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="break-words">
            Share {folder.name} with {who}?
          </AlertDialogTitle>
          <AlertDialogDescription>
            {impact.isPending
              ? "Checking the files inside…"
              : impact.isError
                ? "Couldn't check the files inside, so sharing is paused. Try again."
                : `This shares the folder. ${impactMessage(impact.data)}`}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {update.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{folderActionError(update.error, "change sharing")}</AlertDescription>
          </Alert>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          {impact.isError ? (
            <Button
              onClick={() => {
                void impact.refetch();
              }}
            >
              Try again
            </Button>
          ) : (
            // A plain button: the dialog stays open until the server confirms the change.
            <Button
              disabled={update.isPending || !impact.isSuccess}
              aria-busy={update.isPending}
              onClick={() => {
                update.mutate(
                  shown === "client" ? { visible_to_client: true } : { visible_to_subs: true },
                  {
                    onSuccess: () => {
                      toast.success(`${folder.name} is shared with ${who}.`);
                      onOpenChange(false);
                    },
                  },
                );
              }}
            >
              {update.isPending ? "Sharing…" : `Share with ${who}`}
            </Button>
          )}
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
