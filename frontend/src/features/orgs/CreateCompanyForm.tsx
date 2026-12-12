import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { ApiError, errorDetails } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "@/features/auth/AuthCard";
import { formErrorMessage } from "@/features/auth/serverErrors";
import { TextField } from "@/features/auth/TextField";
import { useCreateOrganization } from "./hooks";
import { createCompanySchema, orgNameMessage, type CreateCompanyValues } from "./schemas";

/**
 * "Create your company" (S0-007 AC1): the organization name only. Trade type, logo, markup and
 * tax rate belong to the Phase 1 onboarding wizard.
 */
export function CreateCompanyForm({ onSuccess }: { onSuccess: () => void }) {
  const create = useCreateOrganization();
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<CreateCompanyValues>({
    resolver: zodResolver(createCompanySchema),
    defaultValues: { name: "" },
  });
  const { errors } = form.formState;

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await create.mutateAsync({ name: values.name });
      onSuccess();
    } catch (err) {
      const nameError =
        err instanceof ApiError && err.status === 422
          ? errorDetails(err).find((d) => d.field === "body.name")
          : undefined;
      if (nameError) {
        form.setError("name", { type: "server", message: orgNameMessage(nameError.code) });
        form.setFocus("name");
      } else if (err instanceof ApiError && err.status === 429) {
        setFormError(formErrorMessage(err));
      } else {
        setFormError("We couldn't create your company. Please try again.");
      }
    }
  });

  return (
    <AuthCard
      title="Create your company"
      description="Your team's projects, clients and files live in this private space. You can add details like your logo later."
    >
      <form
        onSubmit={(e) => void submit(e)}
        noValidate
        className="flex flex-col gap-4"
        aria-busy={create.isPending}
      >
        {formError ? (
          <Alert variant="destructive">
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}
        <TextField
          id="company-name"
          label="Company name"
          autoComplete="organization"
          error={errors.name?.message}
          {...form.register("name")}
        />
        <Button type="submit" className="w-full" disabled={create.isPending}>
          {create.isPending ? "Creating…" : "Create company"}
        </Button>
      </form>
    </AuthCard>
  );
}
