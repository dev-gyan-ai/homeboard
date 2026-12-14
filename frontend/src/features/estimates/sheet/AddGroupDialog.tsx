import { useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CostCodePicker } from "@/features/catalog/cost-codes/CostCodePicker";
import type { SheetActions } from "./actions";
import { sheetErrorMessage } from "./errors";

const NAME_MAX = 120;

/**
 * Add a group (S2-006 AC6): a custom name, or "By cost code" which names the group after the
 * chosen top-level code (the server builds the name).
 */
export function AddGroupDialog({
  open,
  onOpenChange,
  actions,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  actions: SheetActions;
}) {
  const [mode, setMode] = useState<"name" | "code">("name");
  const [name, setName] = useState("");
  const [costCodeId, setCostCodeId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  function reset() {
    setMode("name");
    setName("");
    setCostCodeId(null);
    setError(null);
  }

  async function submit() {
    setError(null);
    const text = name.trim();
    const problem =
      mode === "name"
        ? text === ""
          ? "Enter a group name"
          : text.length > NAME_MAX
            ? `Use at most ${String(NAME_MAX)} characters`
            : null
        : costCodeId === null
          ? "Choose a cost code"
          : null;
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    try {
      await actions.addGroup(
        mode === "name" ? { name: name.trim() } : { costCodeId: costCodeId ?? undefined },
      );
      reset();
      onOpenChange(false);
    } catch (err) {
      setError(sheetErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) reset();
        onOpenChange(next);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add group</DialogTitle>
          <DialogDescription>
            Groups organize lines, such as Demolition or Framing.
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex min-w-0 flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <div role="group" aria-label="Group name source" className="flex gap-2">
            <Button
              type="button"
              variant={mode === "name" ? "default" : "outline"}
              className="min-h-11 flex-1"
              aria-pressed={mode === "name"}
              onClick={() => {
                setMode("name");
              }}
            >
              Custom name
            </Button>
            <Button
              type="button"
              variant={mode === "code" ? "default" : "outline"}
              className="min-h-11 flex-1"
              aria-pressed={mode === "code"}
              onClick={() => {
                setMode("code");
              }}
            >
              By cost code
            </Button>
          </div>
          {mode === "name" ? (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="new-group-name">Group name</Label>
              <Input
                id="new-group-name"
                value={name}
                maxLength={NAME_MAX}
                autoComplete="off"
                onChange={(event) => {
                  setName(event.target.value);
                }}
              />
            </div>
          ) : (
            <CostCodePicker
              label="Cost code division"
              value={costCodeId}
              topLevelOnly
              onChange={setCostCodeId}
            />
          )}
          {error ? (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              className="min-h-11"
              onClick={() => {
                onOpenChange(false);
              }}
            >
              Cancel
            </Button>
            <Button type="submit" className="min-h-11" disabled={saving}>
              {saving ? "Adding…" : "Add group"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
