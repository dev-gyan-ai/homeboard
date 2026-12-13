import { useId, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { MoneyInput } from "@/components/inputs/MoneyInput";
import { PercentInput } from "@/components/inputs/PercentInput";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { TextField } from "@/features/auth/TextField";
import { moneyInputSchema } from "@/lib/money";
import { percentInputSchema } from "@/lib/numbers";
import { CostCodePicker } from "../cost-codes/CostCodePicker";
import { COST_TYPES, COST_TYPE_LABELS, isCostType, type CostType } from "./costTypes";
import { itemSaveError } from "./messages";
import {
  useCreateItem,
  useUpdateItem,
  type CatalogItem,
  type CatalogItemUpdatePayload,
} from "./queries";

const UNIT_SUGGESTIONS = ["sq ft", "LF", "ea", "hr", "CY", "day"] as const;

const schema = z.object({
  name: z
    .string()
    .trim()
    .min(1, "Enter a name.")
    .max(160, "The name can be at most 160 characters."),
  costCodeId: z
    .string()
    .nullable()
    .superRefine((v, ctx) => {
      if (v === null) ctx.addIssue({ code: "custom", message: "Pick a cost code." });
    }),
  costType: z.string().superRefine((v, ctx) => {
    if (!isCostType(v)) ctx.addIssue({ code: "custom", message: "Pick a cost type." });
  }),
  unit: z
    .string()
    .trim()
    .min(1, "Enter a unit, such as sq ft or ea.")
    .max(20, "The unit can be at most 20 characters."),
  unitCost: z.string().trim().min(1, "Enter a unit cost.").pipe(moneyInputSchema),
  // Empty means "use the estimate's markup".
  defaultMarkupPct: z.union([z.literal(""), percentInputSchema]),
});
type Values = z.infer<typeof schema>;

export const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm";

/** Create or edit a catalog item. Full-screen below `md`, one column. */
export function ItemFormDialog({
  open,
  editing,
  onClose,
}: {
  open: boolean;
  editing: CatalogItem | null;
  onClose: () => void;
}) {
  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      <SheetContent side="right" className="w-full max-w-none overflow-y-auto md:max-w-md">
        {open ? <ItemForm editing={editing} onDone={onClose} /> : null}
      </SheetContent>
    </Sheet>
  );
}

function ItemForm({ editing, onDone }: { editing: CatalogItem | null; onDone: () => void }) {
  const uid = useId();
  const create = useCreateItem();
  const update = useUpdateItem(editing?.id ?? "");
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: editing?.name ?? "",
      costCodeId: editing?.cost_code.id ?? null,
      costType: editing?.cost_type ?? "",
      unit: editing?.unit ?? "",
      unitCost: editing?.unit_cost ?? "",
      defaultMarkupPct: editing?.default_markup_pct ?? "",
    },
  });
  const { errors, isSubmitting } = form.formState;

  async function submit(values: Values) {
    setFormError(null);
    const costCodeId = values.costCodeId ?? "";
    const costType = values.costType as CostType;
    try {
      if (editing) {
        const body: CatalogItemUpdatePayload = {};
        if (values.name !== editing.name) body.name = values.name;
        if (costCodeId !== editing.cost_code.id) body.cost_code_id = costCodeId;
        if (costType !== editing.cost_type) body.cost_type = costType;
        if (values.unit !== editing.unit) body.unit = values.unit;
        if (values.unitCost !== editing.unit_cost) body.unit_cost = values.unitCost;
        const markup = values.defaultMarkupPct === "" ? null : values.defaultMarkupPct;
        if (markup !== editing.default_markup_pct) body.default_markup_pct = markup;
        await update.mutateAsync(body);
      } else {
        await create.mutateAsync({
          name: values.name,
          cost_code_id: costCodeId,
          cost_type: costType,
          unit: values.unit,
          unit_cost: values.unitCost,
          default_markup_pct: values.defaultMarkupPct === "" ? null : values.defaultMarkupPct,
        });
      }
      onDone();
    } catch (err) {
      const { field, message } = itemSaveError(err);
      if (field) form.setError(field, { type: "server", message });
      else setFormError(message);
    }
  }

  return (
    <>
      <SheetHeader>
        <SheetTitle>{editing ? "Edit item" : "Add item"}</SheetTitle>
        <SheetDescription>
          Changing a price here does not change estimate lines that already use this item.
        </SheetDescription>
      </SheetHeader>
      <form
        noValidate
        onSubmit={(e) => {
          void form.handleSubmit(submit)(e);
        }}
        className="flex flex-col gap-4 px-4 pb-4"
      >
        <TextField
          id={`${uid}-name`}
          label="Name"
          autoComplete="off"
          error={errors.name?.message}
          {...form.register("name")}
        />
        <div className="flex flex-col gap-2">
          <Controller
            control={form.control}
            name="costCodeId"
            render={({ field }) => (
              <CostCodePicker label="Cost code" value={field.value} onChange={field.onChange} />
            )}
          />
          {errors.costCodeId?.message ? (
            <p role="alert" className="text-sm text-destructive">
              {errors.costCodeId.message}
            </p>
          ) : null}
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor={`${uid}-type`}>Cost type</Label>
          <select
            id={`${uid}-type`}
            className={selectClass}
            aria-invalid={errors.costType ? true : undefined}
            aria-describedby={errors.costType ? `${uid}-type-error` : undefined}
            {...form.register("costType")}
          >
            <option value="">Choose a type</option>
            {COST_TYPES.map((type) => (
              <option key={type} value={type}>
                {COST_TYPE_LABELS[type]}
              </option>
            ))}
          </select>
          {errors.costType?.message ? (
            <p id={`${uid}-type-error`} role="alert" className="text-sm text-destructive">
              {errors.costType.message}
            </p>
          ) : null}
        </div>
        <TextField
          id={`${uid}-unit`}
          label="Unit"
          autoComplete="off"
          list={`${uid}-units`}
          error={errors.unit?.message}
          {...form.register("unit")}
        />
        <datalist id={`${uid}-units`}>
          {UNIT_SUGGESTIONS.map((unit) => (
            <option key={unit} value={unit} />
          ))}
        </datalist>
        <Controller
          control={form.control}
          name="unitCost"
          render={({ field }) => (
            <MoneyInput
              id={`${uid}-cost`}
              label="Unit cost"
              value={field.value}
              onChange={field.onChange}
              error={errors.unitCost?.message}
            />
          )}
        />
        <Controller
          control={form.control}
          name="defaultMarkupPct"
          render={({ field }) => (
            <PercentInput
              id={`${uid}-markup`}
              label="Default markup (optional)"
              value={field.value}
              onChange={field.onChange}
              error={errors.defaultMarkupPct?.message}
            />
          )}
        />
        <p className="-mt-2 text-sm text-muted-foreground">
          Leave the markup empty to use the estimate&apos;s markup.
        </p>
        {formError ? (
          <p role="alert" className="text-sm text-destructive">
            {formError}
          </p>
        ) : null}
        <div className="flex gap-2">
          <Button type="submit" className="min-h-11 flex-1" disabled={isSubmitting}>
            {isSubmitting ? "Saving…" : editing ? "Save changes" : "Add item"}
          </Button>
          <Button type="button" variant="outline" className="min-h-11" onClick={onDone}>
            Cancel
          </Button>
        </div>
      </form>
    </>
  );
}
