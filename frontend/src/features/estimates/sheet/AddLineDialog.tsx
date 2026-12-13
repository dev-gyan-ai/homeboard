import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { MoneyInput } from "@/components/inputs/MoneyInput";
import { PercentInput } from "@/components/inputs/PercentInput";
import { QuantityInput } from "@/components/inputs/QuantityInput";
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
import { CostCodePicker } from "@/features/catalog/cost-codes/CostCodePicker";
import { moneyInputSchema } from "@/lib/money";
import { percentInputSchema, quantityInputSchema } from "@/lib/numbers";
import type { SheetActions } from "./actions";
import { sheetErrorMessage, sheetFieldErrors } from "./errors";
import { DESCRIPTION_MAX, UNIT_MAX } from "./lineFields";

const schema = z.object({
  description: z
    .string()
    .trim()
    .min(1, "Enter a description")
    .max(DESCRIPTION_MAX, `Use at most ${String(DESCRIPTION_MAX)} characters`),
  costCodeId: z.string().min(1, "Choose a cost code"),
  quantity: quantityInputSchema.min(1, "Enter a quantity like 2.5"),
  unit: z
    .string()
    .trim()
    .min(1, "Enter a unit")
    .max(UNIT_MAX, `Use at most ${String(UNIT_MAX)} characters`),
  unitCost: moneyInputSchema,
  markupPct: percentInputSchema.or(z.literal("")),
});
type Values = z.infer<typeof schema>;

const DEFAULTS: Values = {
  description: "",
  costCodeId: "",
  quantity: "1",
  unit: "ea",
  unitCost: "",
  markupPct: "",
};

/**
 * Add a line by hand (S2-006 AC1). `groupId` undefined adds to the "General" group, which the
 * server creates when missing. Leave markup empty to use the estimate's global markup.
 */
export function AddLineDialog({
  open,
  onOpenChange,
  groupId,
  groupName,
  actions,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  groupId?: string | undefined;
  groupName?: string | undefined;
  actions: SheetActions;
}) {
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: DEFAULTS });

  async function onSubmit(values: Values) {
    setFormError(null);
    try {
      await actions.addLine({
        groupId,
        description: values.description,
        costCodeId: values.costCodeId,
        quantity: values.quantity,
        unit: values.unit,
        unitCost: values.unitCost,
        markupPct: values.markupPct === "" ? undefined : values.markupPct,
      });
      form.reset(DEFAULTS);
      onOpenChange(false);
    } catch (err) {
      const fields = sheetFieldErrors(err);
      const names = {
        description: "description",
        cost_code_id: "costCodeId",
        quantity: "quantity",
        unit: "unit",
        unit_cost: "unitCost",
        markup_pct: "markupPct",
      } as const;
      let applied = false;
      for (const [apiName, message] of Object.entries(fields)) {
        const name = apiName in names ? names[apiName as keyof typeof names] : undefined;
        if (name) {
          form.setError(name, { type: "server", message });
          applied = true;
        }
      }
      if (applied) return;
      setFormError(sheetErrorMessage(err));
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          form.reset(DEFAULTS);
          setFormError(null);
        }
        onOpenChange(next);
      }}
    >
      <DialogContent className="max-h-[90dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Add line</DialogTitle>
          <DialogDescription>
            {groupName ? `It will be added to ${groupName}.` : "It will be added to General."}
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex min-w-0 flex-col gap-4"
          onSubmit={(event) => {
            void form.handleSubmit(onSubmit)(event);
          }}
        >
          <TextField
            id="new-line-description"
            label="Description"
            autoComplete="off"
            error={form.formState.errors.description?.message}
            {...form.register("description")}
          />
          <Controller
            control={form.control}
            name="costCodeId"
            render={({ field, fieldState }) => (
              <div className="flex flex-col gap-1.5">
                <CostCodePicker
                  label="Cost code"
                  value={field.value === "" ? null : field.value}
                  onChange={(id) => {
                    field.onChange(id ?? "");
                  }}
                />
                {fieldState.error ? (
                  <p role="alert" className="text-sm text-destructive">
                    {fieldState.error.message}
                  </p>
                ) : null}
              </div>
            )}
          />
          <div className="grid grid-cols-2 gap-3">
            <Controller
              control={form.control}
              name="quantity"
              render={({ field, fieldState }) => (
                <QuantityInput
                  id="new-line-quantity"
                  label="Quantity"
                  value={field.value}
                  onChange={field.onChange}
                  error={fieldState.error?.message}
                />
              )}
            />
            <TextField
              id="new-line-unit"
              label="Unit"
              autoComplete="off"
              error={form.formState.errors.unit?.message}
              {...form.register("unit")}
            />
            <Controller
              control={form.control}
              name="unitCost"
              render={({ field, fieldState }) => (
                <MoneyInput
                  id="new-line-unit-cost"
                  label="Unit cost"
                  value={field.value}
                  onChange={field.onChange}
                  error={fieldState.error?.message}
                />
              )}
            />
            <Controller
              control={form.control}
              name="markupPct"
              render={({ field, fieldState }) => (
                <PercentInput
                  id="new-line-markup"
                  label="Markup (optional)"
                  value={field.value}
                  onChange={field.onChange}
                  error={fieldState.error?.message}
                />
              )}
            />
          </div>
          {formError ? (
            <Alert variant="destructive">
              <AlertDescription>{formError}</AlertDescription>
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
            <Button type="submit" className="min-h-11" disabled={form.formState.isSubmitting}>
              {form.formState.isSubmitting ? "Adding…" : "Add line"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
