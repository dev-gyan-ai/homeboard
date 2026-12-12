import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { ApiError, errorDetails } from "@/api/errors";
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
import { TextField } from "@/features/auth/TextField";
import { fileActionError, useRenameFile } from "./api";
import { MAX_NAME_LENGTH, type FileOut } from "./types";

// The server's wording (files/service.py `_valid_name`).
const NAME_MISSING = "A file needs a name.";
const NAME_TOO_LONG = `The name is longer than ${String(MAX_NAME_LENGTH)} characters.`;

const renameSchema = z.object({
  name: z.string().trim().min(1, NAME_MISSING).max(MAX_NAME_LENGTH, NAME_TOO_LONG),
});
type RenameValues = z.infer<typeof renameSchema>;

/** Rename a file (AC6): only the name changes; the stored file stays. */
export function RenameFileDialog({
  file,
  open,
  onOpenChange,
}: {
  file: FileOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Rename file</DialogTitle>
          <DialogDescription className="break-words">
            The file itself doesn&apos;t change, only its name.
          </DialogDescription>
        </DialogHeader>
        {open ? (
          <RenameForm
            file={file}
            onDone={() => {
              onOpenChange(false);
            }}
          />
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function RenameForm({ file, onDone }: { file: FileOut; onDone: () => void }) {
  const rename = useRenameFile(file);
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<RenameValues>({
    resolver: zodResolver(renameSchema),
    defaultValues: { name: file.name },
  });

  const onSubmit = form.handleSubmit((values) => {
    setFormError(null);
    if (values.name === file.name) {
      onDone();
      return;
    }
    rename.mutate(values.name, {
      onSuccess: () => {
        toast.success("File renamed.");
        onDone();
      },
      onError: (err) => {
        const nameError =
          err instanceof ApiError && err.status === 422
            ? errorDetails(err).find((d) => d.field === "body.name")
            : undefined;
        if (nameError) {
          form.setError("name", {
            type: "server",
            message: values.name.length > MAX_NAME_LENGTH ? NAME_TOO_LONG : NAME_MISSING,
          });
        } else {
          setFormError(fileActionError(err, "rename"));
        }
      },
    });
  });

  return (
    <form onSubmit={(e) => void onSubmit(e)} noValidate className="flex min-w-0 flex-col gap-4">
      <TextField
        id="rename-file-name"
        label="File name"
        autoComplete="off"
        error={form.formState.errors.name?.message}
        {...form.register("name")}
      />
      {formError ? (
        <Alert variant="destructive">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" disabled={rename.isPending} aria-busy={rename.isPending}>
          {rename.isPending ? "Saving…" : "Save name"}
        </Button>
      </DialogFooter>
    </form>
  );
}
