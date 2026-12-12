import { useId, useState, type ComponentProps } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { useForm, type FieldPath } from "react-hook-form";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formErrorMessage } from "@/features/auth/serverErrors";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { orgKeys } from "@/features/orgs/queries";
import { cn } from "@/lib/utils";
import { useCreateProject, useUpdateProject } from "./api";
import {
  applyProjectServerErrors,
  createBody,
  EMPTY_FORM,
  FIELD_ORDER,
  formValuesFromProject,
  MAX_LENGTHS,
  projectFormSchema,
  updateBody,
  type ProjectFormOutput,
  type ProjectFormValues,
} from "./form";
import { CONTRACT_TYPE_LABELS, CONTRACT_TYPES, type Project } from "./options";

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm";

type FieldProps = {
  form: ReturnType<typeof useForm<ProjectFormValues, unknown, ProjectFormOutput>>;
  name: FieldPath<ProjectFormValues>;
  label: string;
  hint?: string;
  inputProps?: ComponentProps<typeof Input>;
};

/** A labelled text input with its hint and error wired up for screen readers. */
function Field({ form, name, label, hint, inputProps }: FieldProps) {
  const id = `${useId()}-${name}`;
  const error = form.formState.errors[name]?.message;
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(" ");
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined}
        {...inputProps}
        {...form.register(name)}
      />
      {hint ? (
        <p id={hintId} className="text-sm text-muted-foreground">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Create or edit a project (AC1-AC3, AC9, AC12). A centred dialog from `md` up and a full-screen
 * single-column sheet below it. Contract fields appear only for roles with `financials.view`.
 * Mount it only while open, so each opening starts from fresh values.
 */
export function ProjectFormDialog({
  project,
  onClose,
  onSaved,
}: {
  /** The project to edit; omit to create one. */
  project?: Project;
  onClose: () => void;
  onSaved?: (project: Project) => void;
}) {
  const mode = project ? "edit" : "create";
  const canSeeMoney = usePermission(PERM.FINANCIALS_VIEW);
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  const create = useCreateProject();
  const update = useUpdateProject(project?.id ?? "");
  const pending = create.isPending || update.isPending;
  const [formError, setFormError] = useState<string | null>(null);
  const contractTypeId = useId();
  const contractTypeError = `${contractTypeId}-error`;

  // The values the form opened with: edits send only what differs from them.
  const [initial] = useState(() => (project ? formValuesFromProject(project) : EMPTY_FORM));
  const form = useForm<ProjectFormValues, unknown, ProjectFormOutput>({
    resolver: zodResolver(projectFormSchema(mode)),
    defaultValues: initial,
  });
  const typeError = form.formState.errors.contract_type?.message;

  const submit = form.handleSubmit(
    async (values) => {
      setFormError(null);
      try {
        let saved: Project;
        if (project) {
          const body = updateBody(values, initial, canSeeMoney);
          if (Object.keys(body).length === 0) {
            onClose();
            return;
          }
          saved = await update.mutateAsync(body);
          toast.success("Project saved.");
        } else {
          saved = await create.mutateAsync(createBody(values, canSeeMoney));
          toast.success(`Project ${saved.number} created.`);
        }
        onSaved?.(saved);
        onClose();
      } catch (err) {
        if (applyProjectServerErrors(form, err)) return;
        if (err instanceof ApiError && err.status === 403) {
          setFormError(
            project
              ? "You don't have permission to edit this project."
              : "You don't have permission to create projects.",
          );
          // The role may have changed: refresh it so the screen hides what it can't do.
          void queryClient.invalidateQueries({ queryKey: orgKeys.current(orgId) });
        } else if (err instanceof ApiError && err.status === 404 && project) {
          setFormError("This project no longer exists. It may have been archived.");
        } else if (err instanceof ApiError && err.status === 409) {
          setFormError("We couldn't assign a project number. Type one and try again.");
        } else if (err instanceof ApiError && err.status === 429) {
          setFormError(formErrorMessage(err));
        } else {
          setFormError("We couldn't save the project. Please try again.");
        }
      }
    },
    (errors) => {
      // Client-side errors: move focus to the first invalid field (screen order).
      const first = FIELD_ORDER.find((field) => errors[field]);
      if (first) form.setFocus(first);
    },
  );

  const title = project ? "Edit project" : "New project";

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) onClose();
      }}
    >
      <DialogContent
        showCloseButton={false}
        className={cn(
          // Mobile first: a full-screen sheet; a centred dialog from md up.
          "flex h-dvh max-h-dvh w-full max-w-full flex-col gap-0 rounded-none border-0 p-0",
          "md:h-auto md:max-h-[90dvh] md:max-w-2xl md:rounded-lg md:border",
        )}
      >
        <DialogHeader className="border-b p-4 text-left">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {project
              ? `Update ${project.name}.`
              : "Only the name is required. You can fill in the rest later."}
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          onSubmit={(e) => void submit(e)}
          aria-busy={pending}
          className="flex min-h-0 flex-1 flex-col"
        >
          <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
            {formError ? (
              <Alert variant="destructive">
                <AlertDescription>{formError}</AlertDescription>
              </Alert>
            ) : null}
            <Field
              form={form}
              name="name"
              label="Project name"
              inputProps={{ autoComplete: "off", maxLength: MAX_LENGTHS.name }}
            />
            <Field
              form={form}
              name="number"
              label={project ? "Project number" : "Project number (optional)"}
              {...(project ? {} : { hint: "Leave blank to number it automatically, like P-0001." })}
              inputProps={{ autoComplete: "off", maxLength: MAX_LENGTHS.number }}
            />
            <fieldset className="flex min-w-0 flex-col gap-4">
              <legend className="mb-2 text-sm font-medium">Address</legend>
              <Field
                form={form}
                name="street"
                label="Street"
                inputProps={{ autoComplete: "address-line1" }}
              />
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <Field
                  form={form}
                  name="city"
                  label="City"
                  inputProps={{ autoComplete: "address-level2" }}
                />
                <Field
                  form={form}
                  name="state"
                  label="State"
                  inputProps={{ autoComplete: "address-level1" }}
                />
                <Field
                  form={form}
                  name="postal_code"
                  label="Postal code"
                  inputProps={{ autoComplete: "postal-code", inputMode: "numeric" }}
                />
              </div>
            </fieldset>
            {/* Contract type is shown to everyone who can edit; the value needs financials.view. */}
            <fieldset className="flex min-w-0 flex-col gap-4">
              <legend className="mb-2 text-sm font-medium">Contract</legend>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="flex min-w-0 flex-col gap-2">
                  <Label htmlFor={contractTypeId}>Contract type</Label>
                  <select
                    id={contractTypeId}
                    className={selectClass}
                    aria-invalid={typeError ? true : undefined}
                    aria-describedby={typeError ? contractTypeError : undefined}
                    {...form.register("contract_type")}
                  >
                    <option value="">Not set</option>
                    {CONTRACT_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {CONTRACT_TYPE_LABELS[type]}
                      </option>
                    ))}
                  </select>
                  {typeError ? (
                    <p id={contractTypeError} className="text-sm text-destructive">
                      {typeError}
                    </p>
                  ) : null}
                </div>
                {canSeeMoney ? (
                  <Field
                    form={form}
                    name="contract_value"
                    label="Contract value ($)"
                    hint="For example 125000.00"
                    inputProps={{ inputMode: "decimal", autoComplete: "off" }}
                  />
                ) : null}
              </div>
            </fieldset>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <Field
                form={form}
                name="start_date"
                label="Start date"
                inputProps={{ type: "date" }}
              />
              <Field
                form={form}
                name="projected_completion_date"
                label="Projected completion"
                inputProps={{ type: "date" }}
              />
            </div>
          </div>
          <DialogFooter className="border-t p-4">
            <Button type="button" variant="outline" onClick={onClose} disabled={pending}>
              Cancel
            </Button>
            <Button type="submit" disabled={pending}>
              {pending ? "Saving…" : project ? "Save changes" : "Create project"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
