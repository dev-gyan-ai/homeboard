import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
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
import { templateErrorMessage, useSaveAsTemplate } from "./queries";
import { saveTemplateSchema, type SaveTemplateValues } from "./schema";

/**
 * Save an estimate as a template (AC1): a single column, full screen below `md`. The name
 * starts as the estimate's name; a taken name is shown on the field (422 `template_name_taken`).
 */
export function SaveAsTemplateDialog({
  estimateId,
  estimateName,
  open,
  onOpenChange,
}: {
  estimateId: string;
  estimateName: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const save = useSaveAsTemplate();
  const [formError, setFormError] = useState<string | null>(null);
  const defaults: SaveTemplateValues = { name: estimateName, description: "" };
  const form = useForm<SaveTemplateValues>({
    resolver: zodResolver(saveTemplateSchema),
    defaultValues: defaults,
  });

  async function onSubmit(values: SaveTemplateValues) {
    setFormError(null);
    try {
      const template = await save.mutateAsync({
        estimateId,
        name: values.name,
        description: values.description,
      });
      onOpenChange(false);
      toast.success(`Saved as template "${template.name}".`);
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
          form.reset({ name: estimateName, description: "" });
        }
        onOpenChange(next);
      }}
    >
      <DialogContent className="max-md:inset-0 max-md:h-dvh max-md:max-w-none max-md:translate-x-0 max-md:translate-y-0 max-md:content-start max-md:rounded-none">
        <DialogHeader>
          <DialogTitle>Save as template</DialogTitle>
          <DialogDescription>
            Copies the markup, tax rate, groups and lines. It never copies the lead, project or
            status.
          </DialogDescription>
        </DialogHeader>
        <form
          onSubmit={(event) => {
            void form.handleSubmit(onSubmit)(event);
          }}
          noValidate
          className="flex flex-col gap-4"
        >
          <TextField
            id="save-template-name"
            label="Template name"
            autoComplete="off"
            error={form.formState.errors.name?.message}
            {...form.register("name")}
          />
          <div className="flex flex-col gap-2">
            <Label htmlFor="save-template-description">Description (optional)</Label>
            <Textarea
              id="save-template-description"
              rows={3}
              aria-invalid={descriptionError ? true : undefined}
              aria-describedby={descriptionError ? "save-template-description-error" : undefined}
              {...form.register("description")}
            />
            {descriptionError ? (
              <p id="save-template-description-error" className="text-sm text-destructive">
                {descriptionError}
              </p>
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
            <Button type="submit" className="min-h-11" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save template"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
