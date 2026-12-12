import { useId, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useFieldArray, useForm, useWatch } from "react-hook-form";
import { PlusIcon, XIcon } from "lucide-react";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { TextField } from "@/features/auth/TextField";
import { formErrorMessage } from "@/features/auth/serverErrors";
import { ContactPicker } from "@/features/contacts/ContactPicker";
import { TeamMemberSelect } from "@/features/team/TeamMemberSelect";
import { selectClass } from "./LeadFilters";
import { LEAD_SOURCES, LEAD_SOURCE_LABELS, PROJECT_TYPES, PROJECT_TYPE_LABELS } from "./options";
import type { Lead } from "./queries";
import {
  MAX_LEAD_CONTACTS,
  SALE_DATE_MAX,
  SALE_DATE_MIN,
  emptyContactRow,
  leadFormSchema,
  leadServerErrors,
  type LeadFormValues,
} from "./schemas";

export type LeadFormMode = "create" | "edit";

/** Plain wording for errors that don't point at a field. */
function formLevelMessage(err: unknown, mode: LeadFormMode): string {
  if (err instanceof ApiError) {
    if (err.code === "contact_archived") {
      return "One of these contacts was archived. Remove it or choose another contact.";
    }
    if (err.status === 404) {
      return mode === "create"
        ? "One of these contacts is no longer available. Remove it and choose it again."
        : "This lead or one of its contacts is no longer available. Reload the page and try again.";
    }
    if (err.status === 403) return "You don't have permission to change leads.";
    if (err.status === 429) return formErrorMessage(err);
  }
  return "We couldn't save this lead. Please try again.";
}

/**
 * Create or edit a lead (S1-003 AC1 to AC3, AC6): one column, 44 px controls. `onSubmit` does the
 * API call and throws an `ApiError` on failure; a 422 is mapped onto the fields with plain
 * wording, anything else shows a form-level alert. Success is reported only through `onSaved`.
 */
export function LeadForm({
  defaultValues,
  mode,
  onSubmit,
  onSaved,
  onCancel,
  submitLabel,
}: {
  defaultValues: LeadFormValues;
  mode: LeadFormMode;
  onSubmit: (values: LeadFormValues) => Promise<Lead | null>;
  onSaved: (lead: Lead | null) => void;
  onCancel: () => void;
  submitLabel: string;
}) {
  const id = useId();
  const [formError, setFormError] = useState<string | null>(null);
  const [contactsServerError, setContactsServerError] = useState<string | null>(null);

  const form = useForm<LeadFormValues>({
    resolver: zodResolver(leadFormSchema),
    defaultValues,
  });
  const {
    register,
    control,
    setValue,
    formState: { errors, isSubmitting },
  } = form;
  const contacts = useFieldArray({ control, name: "contacts" });
  const rows = useWatch({ control, name: "contacts" });
  const primaryIndex = useWatch({ control, name: "primaryIndex" });

  async function save(values: LeadFormValues) {
    setFormError(null);
    setContactsServerError(null);
    try {
      const saved = await onSubmit(values);
      onSaved(saved);
    } catch (err) {
      const fieldErrors = leadServerErrors(err);
      let focused = false;
      for (const [path, message] of fieldErrors) {
        if (path === "contacts.root") {
          setContactsServerError(message);
          continue;
        }
        form.setError(path, { type: "server", message }, { shouldFocus: !focused });
        focused = true;
      }
      if (fieldErrors.length === 0) setFormError(formLevelMessage(err, mode));
    }
  }

  function removeRow(index: number) {
    contacts.remove(index);
    let next = primaryIndex;
    if (index === primaryIndex) next = 0;
    else if (index < primaryIndex) next = primaryIndex - 1;
    setValue("primaryIndex", next, { shouldDirty: true });
  }

  const submit = form.handleSubmit(save);
  const contactsError = errors.contacts?.root?.message ?? contactsServerError;

  return (
    <form
      onSubmit={(e) => void submit(e)}
      noValidate
      className="flex max-w-2xl min-w-0 flex-col gap-5"
      aria-busy={isSubmitting}
    >
      {formError ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription>{formError}</AlertDescription>
        </Alert>
      ) : null}

      <section aria-labelledby={`${id}-contacts`} className="flex min-w-0 flex-col gap-3">
        <h2 id={`${id}-contacts`} className="text-lg font-semibold">
          Contacts
        </h2>
        {contactsError ? (
          <p role="alert" className="text-sm text-destructive">
            {contactsError}
          </p>
        ) : null}
        {contacts.fields.map((field, index) => {
          const row = rows[index];
          const picked = row?.picked ?? null;
          const rowErrors = errors.contacts?.[index];
          const pickedError = rowErrors?.picked?.message;
          const number = String(index + 1);
          return (
            <fieldset
              key={field.id}
              className="flex min-w-0 flex-col gap-3 rounded-xl border p-3"
              aria-describedby={pickedError ? `${id}-c${number}-error` : undefined}
            >
              <legend className="sr-only">{`Contact ${number}`}</legend>
              <Controller
                control={control}
                name={`contacts.${index}.picked`}
                render={({ field: pickedField }) => (
                  <ContactPicker
                    label={`Contact ${number}`}
                    value={pickedField.value}
                    onChange={(value) => {
                      pickedField.onChange(value);
                      setValue(`contacts.${index}.archived`, false);
                    }}
                  />
                )}
              />
              {row?.archived ? (
                <Badge variant="outline" className="self-start">
                  Archived contact
                </Badge>
              ) : null}
              {pickedError ? (
                <p id={`${id}-c${number}-error`} className="text-sm text-destructive">
                  {pickedError}
                </p>
              ) : null}
              {picked?.kind === "new" ? (
                <div className="grid min-w-0 gap-3 sm:grid-cols-2">
                  <TextField
                    id={`${id}-c${number}-email`}
                    label={`Contact ${number} email (optional)`}
                    type="email"
                    inputMode="email"
                    autoComplete="off"
                    error={rowErrors?.email?.message}
                    {...register(`contacts.${index}.email`)}
                  />
                  <TextField
                    id={`${id}-c${number}-phone`}
                    label={`Contact ${number} phone (optional)`}
                    type="tel"
                    inputMode="tel"
                    autoComplete="off"
                    error={rowErrors?.phone?.message}
                    {...register(`contacts.${index}.phone`)}
                  />
                </div>
              ) : null}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm font-medium">
                  <input
                    type="radio"
                    name={`${id}-primary`}
                    className="size-5 accent-primary"
                    checked={primaryIndex === index}
                    onChange={() => {
                      setValue("primaryIndex", index, { shouldDirty: true });
                    }}
                  />
                  Primary contact
                </label>
                {contacts.fields.length > 1 ? (
                  <Button
                    type="button"
                    variant="ghost"
                    aria-label={`Remove contact ${number}`}
                    onClick={() => {
                      removeRow(index);
                    }}
                  >
                    <XIcon aria-hidden="true" />
                    Remove
                  </Button>
                ) : null}
              </div>
            </fieldset>
          );
        })}
        <Button
          type="button"
          variant="outline"
          className="self-start"
          disabled={contacts.fields.length >= MAX_LEAD_CONTACTS}
          onClick={() => {
            contacts.append({ ...emptyContactRow });
          }}
        >
          <PlusIcon aria-hidden="true" />
          Add another contact
        </Button>
      </section>

      <section aria-labelledby={`${id}-details`} className="flex min-w-0 flex-col gap-4">
        <h2 id={`${id}-details`} className="text-lg font-semibold">
          Details
        </h2>
        <TextField
          id={`${id}-title`}
          label="Title"
          autoComplete="off"
          hint={
            mode === "create"
              ? "Leave blank to use the primary contact's name."
              : "Clear it to use the primary contact's name."
          }
          error={errors.title?.message}
          {...register("title")}
        />
        <TextField
          id={`${id}-address`}
          label="Address"
          autoComplete="off"
          error={errors.address?.message}
          {...register("address")}
        />
        <div className="flex min-w-0 flex-col gap-2">
          <Label htmlFor={`${id}-source`}>Source</Label>
          <select
            id={`${id}-source`}
            className={selectClass}
            aria-invalid={errors.source ? true : undefined}
            aria-describedby={errors.source ? `${id}-source-error` : undefined}
            {...register("source")}
          >
            <option value="">Not set</option>
            {LEAD_SOURCES.map((source) => (
              <option key={source} value={source}>
                {LEAD_SOURCE_LABELS[source]}
              </option>
            ))}
          </select>
          {errors.source?.message ? (
            <p id={`${id}-source-error`} className="text-sm text-destructive">
              {errors.source.message}
            </p>
          ) : null}
        </div>
        <div className="flex min-w-0 flex-col gap-2">
          <Label htmlFor={`${id}-type`}>Project type</Label>
          <select
            id={`${id}-type`}
            className={selectClass}
            aria-invalid={errors.projectType ? true : undefined}
            aria-describedby={errors.projectType ? `${id}-type-error` : undefined}
            {...register("projectType")}
          >
            <option value="">Not set</option>
            {PROJECT_TYPES.map((type) => (
              <option key={type} value={type}>
                {PROJECT_TYPE_LABELS[type]}
              </option>
            ))}
          </select>
          {errors.projectType?.message ? (
            <p id={`${id}-type-error`} className="text-sm text-destructive">
              {errors.projectType.message}
            </p>
          ) : null}
        </div>
        <TextField
          id={`${id}-value`}
          label="Estimated value ($)"
          inputMode="decimal"
          autoComplete="off"
          placeholder="25000.00"
          hint="Numbers only, up to 2 decimal places."
          error={errors.estimatedValue?.message}
          {...register("estimatedValue")}
        />
        <TextField
          id={`${id}-confidence`}
          label="Confidence (%)"
          inputMode="numeric"
          autoComplete="off"
          placeholder="0 to 100"
          error={errors.confidence?.message}
          {...register("confidence")}
        />
        <TextField
          id={`${id}-date`}
          label="Projected sale date"
          type="date"
          min={SALE_DATE_MIN}
          max={SALE_DATE_MAX}
          error={errors.projectedSaleDate?.message}
          {...register("projectedSaleDate")}
        />
        <Controller
          control={control}
          name="salespersonUserId"
          render={({ field }) => (
            <TeamMemberSelect
              id={`${id}-salesperson`}
              label="Salesperson"
              allowEmpty
              emptyLabel="No salesperson"
              value={field.value}
              onChange={field.onChange}
              error={errors.salespersonUserId?.message}
            />
          )}
        />
        <div className="flex min-w-0 flex-col gap-2">
          <Label htmlFor={`${id}-notes`}>Notes</Label>
          <Textarea
            id={`${id}-notes`}
            rows={4}
            aria-invalid={errors.notes ? true : undefined}
            aria-describedby={errors.notes ? `${id}-notes-error` : undefined}
            {...register("notes")}
          />
          {errors.notes?.message ? (
            <p id={`${id}-notes-error`} className="text-sm text-destructive">
              {errors.notes.message}
            </p>
          ) : null}
        </div>
      </section>

      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onCancel} disabled={isSubmitting}>
          Cancel
        </Button>
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Saving…" : submitLabel}
        </Button>
      </div>
    </form>
  );
}
