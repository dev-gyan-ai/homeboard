import { useState } from "react";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { estimateErrorMessage, useArchiveEstimate } from "./queries";

/** Archive a Draft version 1 with a confirmation (S2-005 AC7): hidden from lists, never deleted. */
export function ArchiveEstimateButton({
  estimateId,
  name,
  onArchived,
}: {
  estimateId: string;
  name: string;
  onArchived: () => void;
}) {
  const archive = useArchiveEstimate(estimateId);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setError(null);
    try {
      await archive.mutateAsync();
      setOpen(false);
      onArchived();
    } catch (err) {
      setError(estimateErrorMessage(err, "We couldn't archive this estimate. Please try again."));
    }
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setError(null);
      }}
    >
      <AlertDialogTrigger asChild>
        <Button type="button" variant="outline" className="min-h-11">
          Archive
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="[overflow-wrap:anywhere]">{`Archive ${name}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            It will no longer appear in your estimate lists. Nothing is deleted.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={archive.isPending} className="min-h-11">
            Cancel
          </AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            className="min-h-11"
            disabled={archive.isPending}
            onClick={() => void confirm()}
          >
            {archive.isPending ? "Archiving…" : "Archive estimate"}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
