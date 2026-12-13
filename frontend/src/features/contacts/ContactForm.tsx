import { useId, useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { ApiError, errorDetails } from "@/api/errors";
import { INVALID_CHARACTERS_MESSAGE } from "./messages";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { TextField } from "@/features/auth/TextField";
import { formErrorMessage } from "@/features/auth/serverErrors";
import { cn } from "@/lib/utils";
import { DuplicateContactDialog } from "./DuplicateContactDialog";
import { duplicatesFromError, type Contact, type ContactSummary } from "./queries";
import {
  CONTACT_TYPES,
  CONTACT_TYPE_LABELS,
  EMAIL_MESSAGE,
  NAME_OR_COMPANY_MESSAGE,
  PHONE_MESSAGE,
  contactFormSchema,
  contactToFormValues,
  emptyContactValues,
  type ContactFormValues,
} from "./schemas";

const LIMITS: Partial<Record<keyof ContactFormValues, [string, number]>> = {
  name: ["Name", 120],
  company: ["Company", 120],
  trade: ["Trade", 80],
  address: ["Address", 300],
  notes: ["Notes", 2000],
};

/** Plain wording for a server field error: never the raw validator text. */
function serverFieldMessage(field: keyof ContactFormValues, code: string | undefined): string {
  if (code === "invalid_characters") return INVALID_CHARACTERS_MESSAGE;
  if (field === "name" && (code === "name_or_company_required" || code === "validation_error")) {
    return NAME_OR_COMPANY_MESSAGE;
  }
  if (field === "email") return EMAIL_MESSAGE;
  if (field === "phone") return PHONE_MESSAGE;
  const limit = LIMITS[field];
  return limit
    ? `${limit[0]} can be at most ${String(limit[1])} characters.`
    : "Check this field and try again.";
}

const FIELDS = [
  "type",
  "name",
  "company",
  "email",
  "phone",
  "trade",
  "address",
  "notes",
] as const satisfies readonly (keyof ContactFormValues)[];

/**
 * Create or edit form (S1-002 AC1, AC2, AC5). `onSubmit` does the API call; a 409
 * `possible_duplicate` opens the duplicate dialog and "Save anyway" calls it again with
 * `confirmDuplicate: true`.
 */
export function ContactForm({
  contact,
  onSubmit,
  onSaved,
  onCancel,
  submitLabel,
  clientOnly = false,
}: {
  /** Create-only: the contact is always a Client, so the type choice is not shown (S1-015). */
  clientOnly?: boolean;
  contact?: Contact;
  onSubmit: (values: ContactFormValues, confirmDuplicate: boolean) => Promise<Contact>;
  onSaved: (contact: Contact) => void;
  onCancel: () => void;
  submitLabel: string;
}) {
  const id = useId();
  const [formError, setFormError] = useState<string | null>(null);
  const [duplicates, setDuplicates] = useState<ContactSummary[] | null>(null);
  const [pending, setPending] = useState(false);

  const form = useForm<ContactFormValues>({
    resolver: zodResolver(contactFormSchema),
    defaultValues: contact
      ? contactToFormValues(contact)
      : clientOnly
        ? { ...emptyContactValues, type: "client" }
        : emptyContactValues,
  });
  const {
    register,
    control,
    formState: { errors },
  } = form;
  const type = useWatch({ control, name: "type" });
  const showTrade = type !== "client";

  async function save(values: ContactFormValues, confirmDuplicate: boolean) {
    setFormError(null);
    setPending(true);
    try {
      const saved = await onSubmit(
        clientOnly ? { ...values, type: "client" } : values,
        confirmDuplicate,
      );
      setDuplicates(null);
      onSaved(saved);
    } catch (err) {
      const found = duplicatesFromError(err);
      if (found) {
        setDuplicates(found);
        return;
      }
      setDuplicates(null);
      let applied = false;
      if (err instanceof ApiError && err.status === 422) {
        for (const detail of errorDetails(err)) {
          const field = detail.field?.replace(/^body\./, "");
          const known = FIELDS.find((f) => f === field);
          if (!known) continue;
          form.setError(known, {
            type: "server",
            message: serverFieldMessage(known, detail.code),
          });
          applied = true;
        }
      }
      if (!applied) {
        setFormError(
          err instanceof ApiError && err.status === 404
            ? "This contact no longer exists. It may have been archived."
            : err instanceof ApiError && err.status === 429
              ? formErrorMessage(err)
              : "We couldn't save this contact. Please try again.",
        );
      }
    } finally {
      setPending(false);
    }
  }

  const submit = form.handleSubmit((values) => save(values, false));

  return (
    <>
      <form
        onSubmit={(e) => void submit(e)}
        noValidate
        className="flex max-w-2xl flex-col gap-4"
        aria-busy={pending}
      >
        {formError ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}

        <fieldset className="flex flex-col gap-2" hidden={clientOnly}>
          <legend className="mb-2 text-sm font-medium">Type</legend>
          <div className="grid grid-cols-3 gap-2">
            {CONTACT_TYPES.map((option) => (
              <label
                key={option}
                className={cn(
                  "flex min-h-11 cursor-pointer items-center justify-center rounded-md border px-2 text-center text-sm font-medium has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/50",
                  type === option
                    ? "border-primary bg-primary text-primary-foreground"
                    : "bg-background hover:bg-accent",
                )}
              >
                <input
                  type="radio"
                  value={option}
                  className="sr-only"
                  {...register("type")}
                  checked={type === option}
                />
                {CONTACT_TYPE_LABELS[option]}
              </label>
            ))}
          </div>
          {errors.type?.message ? (
            <p className="text-sm text-destructive">{errors.type.message}</p>
          ) : null}
        </fieldset>

        <TextField
          id={`${id}-name`}
          label="Name"
          autoComplete="off"
          error={errors.name?.message}
          {...register("name")}
        />
        <TextField
          id={`${id}-company`}
          label="Company"
          autoComplete="off"
          error={errors.company?.message}
          {...register("company")}
        />
        <TextField
          id={`${id}-email`}
          label="Email"
          type="email"
          inputMode="email"
          autoComplete="off"
          error={errors.email?.message}
          {...register("email")}
        />
        <TextField
          id={`${id}-phone`}
          label="Phone"
          type="tel"
          inputMode="tel"
          autoComplete="off"
          error={errors.phone?.message}
          {...register("phone")}
        />
        {showTrade ? (
          <TextField
            id={`${id}-trade`}
            label="Trade"
            autoComplete="off"
            hint="For example plumbing or electrical."
            error={errors.trade?.message}
            {...register("trade")}
          />
        ) : null}
        <TextField
          id={`${id}-address`}
          label="Address"
          autoComplete="off"
          error={errors.address?.message}
          {...register("address")}
        />
        <div className="flex flex-col gap-2">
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

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="outline" onClick={onCancel} disabled={pending}>
            Cancel
          </Button>
          <Button type="submit" disabled={pending}>
            {pending ? "Saving…" : submitLabel}
          </Button>
        </div>
      </form>
      <DuplicateContactDialog
        duplicates={duplicates ?? []}
        open={duplicates !== null}
        saving={pending}
        onClose={() => {
          setDuplicates(null);
        }}
        onSaveAnyway={() => {
          void save(form.getValues(), true);
        }}
      />
    </>
  );
}
