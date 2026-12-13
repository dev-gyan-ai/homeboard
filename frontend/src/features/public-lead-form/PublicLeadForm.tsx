import { useEffect, useRef, useState, type ReactNode } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch, type FieldErrors } from "react-hook-form";
import { ApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { applyServerErrors } from "@/features/auth/serverErrors";
import { PROJECT_TYPES, PROJECT_TYPE_LABELS } from "@/features/leads/options";
import { cn } from "@/lib/utils";
import { FormUnavailable } from "./FormUnavailable";
import { usePublicLeadForm, useSubmitLeadForm } from "./queries";
import {
  MESSAGE_MAX,
  emptyPublicLeadFormValues,
  publicLeadFormSchema,
  toSubmission,
  type PublicLeadFormValues,
} from "./schemas";
import { newSubmissionId } from "./submissionId";
import { ThankYou } from "./ThankYou";

export const TRY_LATER = "Please try again later.";
const GENERIC_ERROR = "Something went wrong. Please try again.";
const TOO_LARGE = "Your message is too long to send. Shorten it and try again.";

// 16 px text at every width (no zoom on focus in iOS) and 44 px targets (S1-006 AC10).
const controlClass = "h-11 text-base md:text-base";
const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive";

type FieldName = Exclude<keyof PublicLeadFormValues, "hp_k3x9">;

const FIELD_LABELS: Record<FieldName, string> = {
  name: "Name",
  email: "Email",
  phone: "Phone",
  address: "Project address",
  project_type: "Project type",
  message: "Tell us about your project",
};

const FIELD_ORDER: FieldName[] = ["name", "email", "phone", "address", "project_type", "message"];

const fieldId = (name: FieldName) => `lead-form-${name}`;
const errorId = (name: FieldName) => `lead-form-${name}-error`;

function Field({
  name,
  required = false,
  error,
  hint,
  children,
}: {
  name: FieldName;
  required?: boolean;
  error: string | undefined;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={fieldId(name)} className="text-base">
        {FIELD_LABELS[name]}
        {required ? (
          <span className="font-normal text-muted-foreground"> (required)</span>
        ) : (
          <span className="font-normal text-muted-foreground"> (optional)</span>
        )}
      </Label>
      {children}
      {hint}
      {error ? (
        <p id={errorId(name)} className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}

/** aria wiring for one control: invalid state and the error (plus an optional hint) it describes. */
function described(name: FieldName, error: string | undefined, hintId?: string) {
  const ids = [error ? errorId(name) : null, hintId ?? null].filter(Boolean).join(" ");
  return {
    id: fieldId(name),
    "aria-invalid": error ? true : undefined,
    "aria-describedby": ids || undefined,
  };
}

function summaryItems(errors: FieldErrors<PublicLeadFormValues>) {
  return FIELD_ORDER.flatMap((name) => {
    const message = errors[name]?.message;
    return message ? [{ name, message }] : [];
  });
}

/**
 * The hosted form (S1-006 AC1 to AC5, AC10). One column, 16 px text, 44 px targets; field errors
 * are shown inline and the typed values are kept; on a failed submit an error summary
 * (`role="alert"`) takes focus. A hidden honeypot field catches bots.
 */
export function PublicLeadForm({
  publicKey,
  onUnavailable,
}: {
  publicKey: string;
  onUnavailable: () => void;
}) {
  const [submissionId] = useState(newSubmissionId);
  const [thanks, setThanks] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [showSummary, setShowSummary] = useState(false);
  const [focusTick, setFocusTick] = useState(0);
  const summaryRef = useRef<HTMLDivElement>(null);
  const submit = useSubmitLeadForm(publicKey);

  const form = useForm<PublicLeadFormValues>({
    resolver: zodResolver(publicLeadFormSchema),
    defaultValues: emptyPublicLeadFormValues,
  });
  const {
    register,
    control,
    formState: { errors },
  } = form;
  const message = useWatch({ control, name: "message" });

  useEffect(() => {
    if (focusTick > 0) summaryRef.current?.focus();
  }, [focusTick]);

  const announce = () => {
    setShowSummary(true);
    setFocusTick((n) => n + 1);
  };

  const onSubmit = form.handleSubmit(
    async (values) => {
      setFormError(null);
      setShowSummary(false);
      try {
        const result = await submit.mutateAsync(toSubmission(values, submissionId));
        setThanks(result.message);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          onUnavailable();
          return;
        }
        if (err instanceof ApiError && err.status === 422 && applyServerErrors(form, err)) {
          announce();
          return;
        }
        if (err instanceof ApiError && err.status === 429) setFormError(TRY_LATER);
        else if (err instanceof ApiError && err.status === 413) setFormError(TOO_LARGE);
        else setFormError(GENERIC_ERROR);
        setFocusTick((n) => n + 1);
      }
    },
    () => {
      setFormError(null);
      announce();
    },
  );

  if (thanks !== null) return <ThankYou message={thanks} />;

  const items = summaryItems(errors);
  const counterId = "lead-form-message-count";

  return (
    <form onSubmit={(e) => void onSubmit(e)} noValidate className="relative flex flex-col gap-5">
      {formError || (showSummary && items.length > 0) ? (
        <div
          ref={summaryRef}
          role="alert"
          tabIndex={-1}
          className="rounded-lg border border-destructive/50 px-4 py-3 text-destructive outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
        >
          {formError ? (
            <p>{formError}</p>
          ) : (
            <>
              <p className="font-medium">Please check these fields:</p>
              <ul className="mt-1 list-disc pl-5">
                {items.map((item) => (
                  <li key={item.name}>
                    {FIELD_LABELS[item.name]}: {item.message}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      ) : null}

      <Field name="name" required error={errors.name?.message}>
        <Input
          {...described("name", errors.name?.message)}
          className={controlClass}
          autoComplete="name"
          aria-required="true"
          {...register("name")}
        />
      </Field>
      <Field name="email" required error={errors.email?.message}>
        <Input
          {...described("email", errors.email?.message)}
          className={controlClass}
          type="email"
          inputMode="email"
          autoComplete="email"
          aria-required="true"
          {...register("email")}
        />
      </Field>
      <Field name="phone" error={errors.phone?.message}>
        <Input
          {...described("phone", errors.phone?.message)}
          className={controlClass}
          type="tel"
          inputMode="tel"
          autoComplete="tel"
          {...register("phone")}
        />
      </Field>
      <Field name="address" error={errors.address?.message}>
        <Input
          {...described("address", errors.address?.message)}
          className={controlClass}
          autoComplete="street-address"
          {...register("address")}
        />
      </Field>
      <Field name="project_type" error={errors.project_type?.message}>
        <select
          {...described("project_type", errors.project_type?.message)}
          className={selectClass}
          {...register("project_type")}
        >
          <option value="">Choose one</option>
          {PROJECT_TYPES.map((type) => (
            <option key={type} value={type}>
              {PROJECT_TYPE_LABELS[type]}
            </option>
          ))}
        </select>
      </Field>
      <Field
        name="message"
        error={errors.message?.message}
        hint={
          <p id={counterId} className="text-sm text-muted-foreground">
            {message.length} / {MESSAGE_MAX} characters
          </p>
        }
      >
        <Textarea
          {...described("message", errors.message?.message, counterId)}
          className={cn("min-h-32 text-base md:text-base")}
          rows={5}
          {...register("message")}
        />
      </Field>

      {/* Honeypot: off-screen (not display:none, which some bots skip), out of the tab order and
          hidden from assistive technology. Its name and id mean nothing to browser autofill and
          password managers (no "website", "url" or "company"). People never fill it in; bots often
          do, and the server then keeps the submission as "possible spam" for the owner to review,
          so a real visitor is never lost. */}
      <div aria-hidden="true" className="absolute -left-[9999px] top-0 h-px w-px overflow-hidden">
        <label htmlFor="hp_k3x9">Leave this field empty</label>
        <input
          id="hp_k3x9"
          type="text"
          tabIndex={-1}
          autoComplete="off"
          data-lpignore="true"
          data-1p-ignore="true"
          data-form-type="other"
          {...register("hp_k3x9")}
        />
      </div>

      <Button type="submit" className="h-11 w-full text-base" disabled={submit.isPending}>
        {submit.isPending ? "Sending…" : "Send"}
      </Button>
    </form>
  );
}

/** The hosted page body: loads the form's public settings, then shows the form or a result. */
export function PublicLeadFormPage({ publicKey }: { publicKey: string }) {
  const query = usePublicLeadForm(publicKey);
  const [unavailable, setUnavailable] = useState(false);

  if (unavailable) return <FormUnavailable />;
  if (query.isPending) {
    return (
      <p role="status" className="py-8 text-center text-muted-foreground">
        Loading the form…
      </p>
    );
  }
  if (query.isError) {
    const err = query.error;
    if (err instanceof ApiError && err.status === 404) return <FormUnavailable />;
    return (
      <div role="alert" className="flex flex-col items-center gap-4 py-8 text-center">
        <p>{err instanceof ApiError && err.status === 429 ? TRY_LATER : GENERIC_ERROR}</p>
        <Button className="h-11" variant="outline" onClick={() => void query.refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold break-words">{query.data.company_name}</h1>
        <p className="text-muted-foreground">
          Tell us about your project and we&apos;ll get back to you.
        </p>
      </header>
      <PublicLeadForm
        publicKey={publicKey}
        onUnavailable={() => {
          setUnavailable(true);
        }}
      />
    </div>
  );
}
