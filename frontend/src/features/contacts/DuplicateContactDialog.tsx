import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { ContactSummary } from "./queries";
import { CONTACT_TYPE_LABELS } from "./schemas";

/**
 * Shown on a 409 `possible_duplicate` (S1-002 AC5): names the existing contact(s), lets the user
 * open one, or save anyway (the form resubmits with `confirm_duplicate: true`).
 */
export function DuplicateContactDialog({
  duplicates,
  open,
  saving,
  onSaveAnyway,
  onClose,
}: {
  duplicates: ContactSummary[];
  open: boolean;
  saving: boolean;
  onSaveAnyway: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>This contact may already exist</DialogTitle>
          <DialogDescription>
            {duplicates.length === 1
              ? "A contact with this email address is already saved:"
              : "Contacts with this email address are already saved:"}
          </DialogDescription>
        </DialogHeader>
        <ul className="flex flex-col gap-2">
          {duplicates.map((contact) => (
            <li
              key={contact.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-3"
            >
              <div className="min-w-0">
                <p className="truncate font-medium">{contact.display_name}</p>
                <p className="truncate text-sm text-muted-foreground">
                  {CONTACT_TYPE_LABELS[contact.type]}
                  {contact.email ? ` · ${contact.email}` : ""}
                </p>
              </div>
              <Button asChild variant="outline">
                <Link
                  to="/contacts/$contactId"
                  params={{ contactId: contact.id }}
                  aria-label={`Open ${contact.display_name}`}
                >
                  Open
                </Link>
              </Button>
            </li>
          ))}
        </ul>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose} disabled={saving}>
            Go back
          </Button>
          <Button type="button" onClick={onSaveAnyway} disabled={saving} aria-busy={saving}>
            {saving ? "Saving…" : "Save anyway"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
