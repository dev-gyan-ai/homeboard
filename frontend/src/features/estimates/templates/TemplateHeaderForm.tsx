import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { PercentInput } from "@/components/inputs/PercentInput";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { TextField } from "@/features/auth/TextField";
import { applyServerErrors } from "@/features/auth/serverErrors";
import { formatPercent } from "@/lib/numbers";
import { templateErrorMessage } from "./queries";
import { templateHeaderSchema, type TemplateHeaderValues } from "./schema";
import type { Template } from "./types";
import { useUpdateTemplateHeader } from "./useTemplateSheetActions";

/** Name, description and global markup of a template; read-only text when not editable. */
export function TemplateHeaderForm({ template }: { template: Template }) {
  const update = useUpdateTemplateHeader(template.id);
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<TemplateHeaderValues>({
    resolver: zodResolver(templateHeaderSchema),
    values: {
      name: template.name,
      description: template.description ?? "",
      globalMarkupPct: template.global_markup_pct,
    },
  });

  if (!template.editable) {
    return (
      <dl className="grid min-w-0 gap-2 text-sm sm:grid-cols-2" data-testid="template-readonly">
        <div className="min-w-0">
          <dt className="text-muted-foreground">Description</dt>
          <dd className="[overflow-wrap:anywhere]">{template.description ?? "No description"}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Global markup</dt>
          <dd>{formatPercent(template.global_markup_pct)}</dd>
        </div>
      </dl>
    );
  }

  async function onSubmit(values: TemplateHeaderValues) {
    setFormError(null);
    const changes: { name?: string; description?: string | null; global_markup_pct?: string } = {};
    if (values.name !== template.name) changes.name = values.name;
    if (values.description !== (template.description ?? "")) {
      changes.description = values.description || null;
    }
    if (values.globalMarkupPct !== template.global_markup_pct) {
      changes.global_markup_pct = values.globalMarkupPct;
    }
    if (Object.keys(changes).length === 0) return;
    try {
      await update.mutateAsync(changes);
      toast.success("Template saved.");
    } catch (err) {
      if (err instanceof ApiError && err.code === "template_name_taken") {
        form.setError("name", { type: "server", message: templateErrorMessage(err, "") });
        return;
      }
      if (applyServerErrors(form, err, { global_markup_pct: "globalMarkupPct" })) return;
      setFormError(templateErrorMessage(err, "We couldn't save this template. Please try again."));
    }
  }

  const descriptionError = form.formState.errors.description?.message;
  return (
    <form
      onSubmit={(event) => {
        void form.handleSubmit(onSubmit)(event);
      }}
      noValidate
      className="flex min-w-0 flex-col gap-4 md:max-w-xl"
    >
      <TextField
        id="template-name"
        label="Name"
        autoComplete="off"
        error={form.formState.errors.name?.message}
        {...form.register("name")}
      />
      <div className="flex flex-col gap-2">
        <Label htmlFor="template-description">Description</Label>
        <Textarea
          id="template-description"
          rows={2}
          aria-invalid={descriptionError ? true : undefined}
          {...form.register("description")}
        />
        {descriptionError ? <p className="text-sm text-destructive">{descriptionError}</p> : null}
      </div>
      <Controller
        control={form.control}
        name="globalMarkupPct"
        render={({ field, fieldState }) => (
          <PercentInput
            id="template-markup"
            label="Global markup"
            value={field.value}
            onChange={field.onChange}
            error={fieldState.error?.message}
          />
        )}
      />
      {formError ? (
        <Alert variant="destructive">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}
      <Button type="submit" className="min-h-11 w-fit" disabled={update.isPending}>
        {update.isPending ? "Saving…" : "Save changes"}
      </Button>
    </form>
  );
}
