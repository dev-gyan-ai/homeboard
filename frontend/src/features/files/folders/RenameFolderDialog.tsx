import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import type { z } from "zod";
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
import { folderActionError, folderNameError, useUpdateFolder, type FolderOut } from "./api";
import { folderNameSchema } from "./folderText";

type NameValues = z.infer<typeof folderNameSchema>;

/** Rename a folder (AC3): the files inside stay where they are. */
export function RenameFolderDialog({
  projectId,
  folder,
  open,
  onOpenChange,
}: {
  projectId: string;
  folder: FolderOut;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Rename folder</DialogTitle>
          <DialogDescription>The files inside stay where they are.</DialogDescription>
        </DialogHeader>
        {open ? (
          <RenameForm
            projectId={projectId}
            folder={folder}
            onDone={() => {
              onOpenChange(false);
            }}
          />
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function RenameForm({
  projectId,
  folder,
  onDone,
}: {
  projectId: string;
  folder: FolderOut;
  onDone: () => void;
}) {
  const update = useUpdateFolder(projectId, folder.id);
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<NameValues>({
    resolver: zodResolver(folderNameSchema),
    defaultValues: { name: folder.name },
  });

  const onSubmit = form.handleSubmit((values) => {
    setFormError(null);
    if (values.name === folder.name) {
      onDone();
      return;
    }
    update.mutate(
      { name: values.name },
      {
        onSuccess: () => {
          toast.success("Folder renamed.");
          onDone();
        },
        onError: (err) => {
          const nameError = folderNameError(err);
          if (nameError) form.setError("name", { type: "server", message: nameError });
          else setFormError(folderActionError(err, "rename the folder"));
        },
      },
    );
  });

  return (
    <form onSubmit={(e) => void onSubmit(e)} noValidate className="flex min-w-0 flex-col gap-4">
      <TextField
        id="rename-folder-name"
        label="Folder name"
        autoComplete="off"
        enterKeyHint="done"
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
        <Button type="submit" disabled={update.isPending} aria-busy={update.isPending}>
          {update.isPending ? "Saving…" : "Save name"}
        </Button>
      </DialogFooter>
    </form>
  );
}
