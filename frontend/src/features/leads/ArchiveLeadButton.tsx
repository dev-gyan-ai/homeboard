import { useState } from "react";
import { ApiError } from "@/api/errors";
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
import { useArchiveLead } from "./queries";

/** Archive with a confirmation (S1-003 AC6): hidden from lists, never hard-deleted. */
export function ArchiveLeadButton({
  leadId,
  title,
  onArchived,
}: {
  leadId: string;
  title: string;
  onArchived: () => void;
}) {
  const archive = useArchiveLead(leadId);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setError(null);
    try {
      await archive.mutateAsync();
      setOpen(false);
      onArchived();
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 404
          ? "This lead was already archived."
          : "We couldn't archive this lead. Please try again.",
      );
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
        <Button type="button" variant="outline">
          Archive
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="[overflow-wrap:anywhere]">{`Archive ${title}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            It will no longer appear in your leads. Its history is kept.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={archive.isPending}>Cancel</AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            disabled={archive.isPending}
            onClick={() => void confirm()}
          >
            {archive.isPending ? "Archiving…" : "Archive lead"}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
