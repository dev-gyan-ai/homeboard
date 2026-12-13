import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { PercentInput } from "@/components/inputs/PercentInput";
import { TextField } from "@/features/auth/TextField";
import { applyServerErrors } from "@/features/auth/serverErrors";
import { formatPercent } from "@/lib/numbers";
import { estimateHeaderSchema, type EstimateHeaderValues } from "./schema";
import { useUpdateEstimateHeader } from "../sheet/useEstimateSheetActions";
import { estimateErrorMessage, type Estimate } from "./queries";

/**
 * Name and global markup of an estimate (S2-005 AC6). Editable only while `estimate.editable`
 * (Draft and `estimates.manage`); otherwise read-only text. Sends only the changed fields.
 */
export function EstimateHeaderForm({ estimate }: { estimate: Estimate }) {
  const update = useUpdateEstimateHeader(estimate.id);
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<EstimateHeaderValues>({
    resolver: zodResolver(estimateHeaderSchema),
    values: { name: estimate.name, globalMarkupPct: estimate.global_markup_pct },
  });

  if (!estimate.editable) {
    return (
      <dl
        className="grid min-w-0 gap-2 text-sm sm:grid-cols-2"
        data-testid="estimate-header-readonly"
      >
        <div className="min-w-0">
          <dt className="text-muted-foreground">Name</dt>
          <dd className="[overflow-wrap:anywhere]">{estimate.name}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Global markup</dt>
          <dd>{formatPercent(estimate.global_markup_pct)}</dd>
        </div>
      </dl>
    );
  }

  async function onSubmit(values: EstimateHeaderValues) {
    setFormError(null);
    const changes: { name?: string; global_markup_pct?: string } = {};
    if (values.name !== estimate.name) changes.name = values.name;
    if (values.globalMarkupPct !== estimate.global_markup_pct) {
      changes.global_markup_pct = values.globalMarkupPct;
    }
    if (Object.keys(changes).length === 0) return;
    try {
      await update.mutateAsync(changes);
      toast.success("Estimate saved.");
    } catch (err) {
      if (applyServerErrors(form, err, { global_markup_pct: "globalMarkupPct" })) return;
      setFormError(estimateErrorMessage(err, "We couldn't save this estimate. Please try again."));
    }
  }

  return (
    <form
      onSubmit={(event) => {
        void form.handleSubmit(onSubmit)(event);
      }}
      noValidate
      className="flex min-w-0 flex-col gap-4 md:max-w-xl"
    >
      <TextField
        id="estimate-name"
        label="Name"
        autoComplete="off"
        error={form.formState.errors.name?.message}
        {...form.register("name")}
      />
      <Controller
        control={form.control}
        name="globalMarkupPct"
        render={({ field, fieldState }) => (
          <PercentInput
            id="estimate-markup"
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
