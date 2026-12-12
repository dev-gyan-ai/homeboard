import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { CONTROL_CHARS_MESSAGE, hasControlChars } from "./schemas";

export const LOST_REASON_MAX = 500;
const TOO_LONG = `The reason can be at most ${String(LOST_REASON_MAX)} characters.`;

/**
 * Moving a lead to Lost (S1-003 AC5): an optional free-text reason. `onConfirm` saves and throws
 * on failure; `error` is the parent's plain-language message for a failed save.
 */
export function LostReasonDialog({
  open,
  saving,
  error,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  saving: boolean;
  error: string | null;
  onConfirm: (reason: string | null) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [reason, setReason] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const shown = localError ?? error;

  function confirm() {
    const trimmed = reason.trim();
    if (trimmed.length > LOST_REASON_MAX) {
      setLocalError(TOO_LONG);
      return;
    }
    if (hasControlChars(trimmed, true)) {
      setLocalError(CONTROL_CHARS_MESSAGE);
      return;
    }
    setLocalError(null);
    onConfirm(trimmed === "" ? null : trimmed);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !saving) {
          setReason("");
          setLocalError(null);
          onCancel();
        }
      }}
    >
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>Mark this lead as lost?</DialogTitle>
          <DialogDescription>
            You can note why. The lead stays in your list, and you can move it back later.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-2">
          <Label htmlFor={`${id}-reason`}>Lost reason (optional)</Label>
          <Textarea
            id={`${id}-reason`}
            rows={3}
            maxLength={LOST_REASON_MAX + 100}
            aria-invalid={shown ? true : undefined}
            aria-describedby={`${id}-count${shown ? ` ${id}-error` : ""}`}
            value={reason}
            onChange={(e) => {
              setReason(e.target.value);
            }}
          />
          <p id={`${id}-count`} className="text-sm text-muted-foreground">
            {`${String(reason.trim().length)} / ${String(LOST_REASON_MAX)}`}
          </p>
          {shown ? (
            <p id={`${id}-error`} role="alert" className="text-sm text-destructive">
              {shown}
            </p>
          ) : null}
        </div>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            disabled={saving}
            onClick={() => {
              setReason("");
              setLocalError(null);
              onCancel();
            }}
          >
            Cancel
          </Button>
          <Button type="button" disabled={saving} onClick={confirm}>
            {saving ? "Saving…" : "Mark as lost"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
