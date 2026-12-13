import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useNavigate } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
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
import { applyServerErrors } from "@/features/auth/serverErrors";
import { estimateHeaderSchema } from "../header/schema";
import { estimateErrorMessage, useCreateEstimate, type EstimateOwner } from "../header/queries";

const schema = estimateHeaderSchema.pick({ name: true });
type Values = { name: string };

/**
 * Create a Draft estimate on a lead or project (S2-005 AC1): one column, full screen below
 * `md`. On success it opens the editor. Reused by S2-013's "New estimate".
 */
export function CreateEstimateDialog({
  owner,
  open,
  onOpenChange,
}: {
  owner: EstimateOwner;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const create = useCreateEstimate();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: "Estimate" },
  });

  async function onSubmit(values: Values) {
    setFormError(null);
    try {
      const estimate = await create.mutateAsync({ name: values.name, owner });
      onOpenChange(false);
      form.reset({ name: "Estimate" });
      await navigate({ to: "/estimates/$estimateId", params: { estimateId: estimate.id } });
    } catch (err) {
      if (applyServerErrors(form, err)) return;
      setFormError(
        estimateErrorMessage(err, "We couldn't create this estimate. Please try again."),
      );
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) {
          setFormError(null);
          form.reset({ name: "Estimate" });
        }
        onOpenChange(next);
      }}
    >
      <DialogContent className="max-md:inset-0 max-md:h-dvh max-md:max-w-none max-md:translate-x-0 max-md:translate-y-0 max-md:content-start max-md:rounded-none">
        <DialogHeader>
          <DialogTitle>Create estimate</DialogTitle>
          <DialogDescription>
            It starts as a Draft, version 1. You can add lines in the editor.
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
            id="create-estimate-name"
            label="Name"
            autoComplete="off"
            error={form.formState.errors.name?.message}
            {...form.register("name")}
          />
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
            <Button type="submit" className="min-h-11" disabled={create.isPending}>
              {create.isPending ? "Creating…" : "Create estimate"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
