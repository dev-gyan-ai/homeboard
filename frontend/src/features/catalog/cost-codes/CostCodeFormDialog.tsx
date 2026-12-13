import { useId, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { TextField } from "@/features/auth/TextField";
import { CostCodePicker } from "./CostCodePicker";
import { useCostCodes, useCreateCostCode, useUpdateCostCode, type CostCode } from "./queries";
import { costCodeSaveError } from "./messages";
import { selfAndDescendantIds } from "./tree";

const schema = z.object({
  code: z.string().trim().min(1, "Enter a code.").max(20, "The code can be at most 20 characters."),
  name: z
    .string()
    .trim()
    .min(1, "Enter a name.")
    .max(120, "The name can be at most 120 characters."),
  parentId: z.string().nullable(),
});
type Values = z.infer<typeof schema>;

/**
 * Create or edit a cost code. `editing` set = edit; otherwise `defaultParentId` pre-selects a
 * parent ("Add sub-code"). Full-screen below `md`.
 */
export function CostCodeFormDialog({
  open,
  editing,
  defaultParentId,
  onClose,
}: {
  open: boolean;
  editing: CostCode | null;
  defaultParentId: string | null;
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
        {open ? (
          <CostCodeForm editing={editing} defaultParentId={defaultParentId} onDone={onClose} />
        ) : null}
      </SheetContent>
    </Sheet>
  );
}

function CostCodeForm({
  editing,
  defaultParentId,
  onDone,
}: {
  editing: CostCode | null;
  defaultParentId: string | null;
  onDone: () => void;
}) {
  const uid = useId();
  const all = useCostCodes(false);
  const create = useCreateCostCode();
  const update = useUpdateCostCode(editing?.id ?? "");
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      code: editing?.code ?? "",
      name: editing?.name ?? "",
      parentId: editing ? editing.parent_id : defaultParentId,
    },
  });
  const { errors, isSubmitting } = form.formState;
  const excluded = editing ? selfAndDescendantIds(all.data ?? [], editing.id) : undefined;

  async function submit(values: Values) {
    setFormError(null);
    try {
      if (editing) {
        await update.mutateAsync({
          code: values.code,
          name: values.name,
          // Only send the parent when the user changed it, so saving can't undo someone else's move.
          ...(values.parentId !== editing.parent_id ? { parent_id: values.parentId } : {}),
        });
      } else {
        await create.mutateAsync({
          code: values.code,
          name: values.name,
          parent_id: values.parentId,
        });
      }
      onDone();
    } catch (err) {
      const { field, message } = costCodeSaveError(err);
      if (field) form.setError(field, { type: "server", message });
      else setFormError(message);
    }
  }

  return (
    <>
      <SheetHeader>
        <SheetTitle>{editing ? "Edit cost code" : "Add cost code"}</SheetTitle>
        <SheetDescription>Codes are unique in your company, even once archived.</SheetDescription>
      </SheetHeader>
      <form
        noValidate
        onSubmit={(e) => {
          void form.handleSubmit(submit)(e);
        }}
        className="flex flex-col gap-4"
      >
        <TextField
          id={`${uid}-code`}
          label="Code"
          autoComplete="off"
          error={errors.code?.message}
          {...form.register("code")}
        />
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
            name="parentId"
            render={({ field }) => (
              <CostCodePicker
                label="Parent code"
                value={field.value}
                onChange={field.onChange}
                allowEmpty
                {...(excluded ? { excludeIds: excluded } : {})}
              />
            )}
          />
          {errors.parentId?.message ? (
            <p role="alert" className="text-sm text-destructive">
              {errors.parentId.message}
            </p>
          ) : null}
        </div>
        {formError ? (
          <p role="alert" className="text-sm text-destructive">
            {formError}
          </p>
        ) : null}
        <div className="flex gap-2">
          <Button type="submit" className="min-h-11 flex-1" disabled={isSubmitting}>
            {isSubmitting ? "Saving…" : editing ? "Save changes" : "Add cost code"}
          </Button>
          <Button type="button" variant="outline" className="min-h-11" onClick={onDone}>
            Cancel
          </Button>
        </div>
      </form>
    </>
  );
}
