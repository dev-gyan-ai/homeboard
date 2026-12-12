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
import { useArchiveContact } from "./queries";

/** Archive with a confirmation (S1-002 AC4): the contact is hidden, never hard-deleted. */
export function ArchiveContactButton({
  contactId,
  displayName,
  onArchived,
}: {
  contactId: string;
  displayName: string;
  onArchived: () => void;
}) {
  const archive = useArchiveContact(contactId);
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
          ? "This contact was already archived."
          : "We couldn't archive this contact. Please try again.",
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
          <AlertDialogTitle>Archive {displayName}?</AlertDialogTitle>
          <AlertDialogDescription>
            They will no longer appear in your contact list or when you pick a contact. Leads and
            projects that already use them keep showing their name.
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
            {archive.isPending ? "Archiving…" : "Archive contact"}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
