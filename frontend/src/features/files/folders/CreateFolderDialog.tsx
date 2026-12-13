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
import { folderActionError, folderNameError, useCreateFolder, type FolderOut } from "./api";
import { folderNameSchema } from "./folderText";

type NameValues = z.infer<typeof folderNameSchema>;

/**
 * New folder (AC2): a single name field. `enterKeyHint="done"` makes the phone keyboard's
 * action key submit, and the server's message (duplicate name, too deep) shows on the field.
 */
export function CreateFolderDialog({
  projectId,
  parent,
  open,
  onOpenChange,
  onCreated,
}: {
  projectId: string;
  parent: FolderOut | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreated?: (folder: FolderOut) => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New folder</DialogTitle>
          <DialogDescription className="break-words">
            {parent ? `Inside ${parent.name}.` : "At the top of the project's files."}
          </DialogDescription>
        </DialogHeader>
        {open ? (
          <CreateForm
            projectId={projectId}
            parent={parent}
            onDone={() => {
              onOpenChange(false);
            }}
            onCreated={onCreated}
          />
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function CreateForm({
  projectId,
  parent,
  onDone,
  onCreated,
}: {
  projectId: string;
  parent: FolderOut | null;
  onDone: () => void;
  onCreated: ((folder: FolderOut) => void) | undefined;
}) {
  const create = useCreateFolder(projectId);
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<NameValues>({
    resolver: zodResolver(folderNameSchema),
    defaultValues: { name: "" },
  });

  const onSubmit = form.handleSubmit((values) => {
    setFormError(null);
    create.mutate(
      { name: values.name, parentId: parent?.id ?? null },
      {
        onSuccess: (folder) => {
          toast.success(`Folder ${folder.name} created.`);
          onCreated?.(folder);
          onDone();
        },
        onError: (err) => {
          const nameError = folderNameError(err);
          if (nameError) form.setError("name", { type: "server", message: nameError });
          else setFormError(folderActionError(err, "create the folder"));
        },
      },
    );
  });

  return (
    <form onSubmit={(e) => void onSubmit(e)} noValidate className="flex min-w-0 flex-col gap-4">
      <TextField
        id="create-folder-name"
        label="Folder name"
        autoComplete="off"
        enterKeyHint="done"
        autoFocus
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
        <Button type="submit" disabled={create.isPending} aria-busy={create.isPending}>
          {create.isPending ? "Creating…" : "Create folder"}
        </Button>
      </DialogFooter>
    </form>
  );
}
