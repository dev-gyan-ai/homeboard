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
import { templateErrorMessage, useArchiveTemplate } from "./queries";

/** Archive a template with a confirmation (AC2): it leaves the list, estimates already started stay. */
export function ArchiveTemplateButton({
  templateId,
  name,
  onArchived,
}: {
  templateId: string;
  name: string;
  onArchived?: () => void;
}) {
  const archive = useArchiveTemplate();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setError(null);
    try {
      await archive.mutateAsync(templateId);
      setOpen(false);
      onArchived?.();
    } catch (err) {
      setError(templateErrorMessage(err, "We couldn't archive this template. Please try again."));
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
        <Button type="button" variant="outline" className="min-h-11" aria-label={`Archive ${name}`}>
          Archive
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="[overflow-wrap:anywhere]">{`Archive ${name}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            It will no longer appear in the template list. Estimates already started from it are not
            changed, and nothing is deleted.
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
            {archive.isPending ? "Archiving…" : "Archive template"}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
