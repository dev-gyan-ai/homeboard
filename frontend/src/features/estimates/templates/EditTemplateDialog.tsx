import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { ApiError } from "@/api/errors";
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
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { TextField } from "@/features/auth/TextField";
import { applyServerErrors } from "@/features/auth/serverErrors";
import { templateErrorMessage, type TemplateChanges } from "./queries";
import { useUpdateTemplateDetails } from "./useTemplateSheetActions";
import { saveTemplateSchema, type SaveTemplateValues } from "./schema";
import type { Template } from "./types";

/** Rename a template or change its description from the list (AC2). */
export function EditTemplateDialog({
  template,
  open,
  onOpenChange,
}: {
  template: Template;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const update = useUpdateTemplateDetails();
  const [formError, setFormError] = useState<string | null>(null);
  const values: SaveTemplateValues = {
    name: template.name,
    description: template.description ?? "",
  };
  const form = useForm<SaveTemplateValues>({
    resolver: zodResolver(saveTemplateSchema),
    values,
  });

  async function onSubmit(next: SaveTemplateValues) {
    setFormError(null);
    const changes: TemplateChanges = {};
    if (next.name !== template.name) changes.name = next.name;
    if (next.description !== (template.description ?? "")) {
      changes.description = next.description || null;
    }
    if (Object.keys(changes).length === 0) {
      onOpenChange(false);
      return;
    }
    try {
      await update.mutateAsync({ templateId: template.id, changes });
      onOpenChange(false);
    } catch (err) {
      if (err instanceof ApiError && err.code === "template_name_taken") {
        form.setError("name", { type: "server", message: templateErrorMessage(err, "") });
        return;
      }
      if (applyServerErrors(form, err)) return;
      setFormError(templateErrorMessage(err, "We couldn't save this template. Please try again."));
    }
  }

  const descriptionError = form.formState.errors.description?.message;
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          setFormError(null);
          form.reset(values);
        }
        onOpenChange(next);
      }}
    >
      <DialogContent className="max-md:inset-0 max-md:h-dvh max-md:max-w-none max-md:translate-x-0 max-md:translate-y-0 max-md:content-start max-md:rounded-none">
        <DialogHeader>
          <DialogTitle>Edit template details</DialogTitle>
          <DialogDescription>Change the name or the description.</DialogDescription>
        </DialogHeader>
        <form
          onSubmit={(event) => {
            void form.handleSubmit(onSubmit)(event);
          }}
          noValidate
          className="flex flex-col gap-4"
        >
          <TextField
            id={`edit-template-name-${template.id}`}
            label="Template name"
            autoComplete="off"
            error={form.formState.errors.name?.message}
            {...form.register("name")}
          />
          <div className="flex flex-col gap-2">
            <Label htmlFor={`edit-template-description-${template.id}`}>Description</Label>
            <Textarea
              id={`edit-template-description-${template.id}`}
              rows={3}
              aria-invalid={descriptionError ? true : undefined}
              {...form.register("description")}
            />
            {descriptionError ? (
              <p className="text-sm text-destructive">{descriptionError}</p>
            ) : null}
          </div>
          {formError ? (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          ) : null}
          <DialogFooter className="gap-2">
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
            <Button type="submit" className="min-h-11" disabled={update.isPending}>
              {update.isPending ? "Saving…" : "Save"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
