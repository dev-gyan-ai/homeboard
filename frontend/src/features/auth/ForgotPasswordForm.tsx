import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "./AuthCard";
import { useForgotPassword } from "./hooks";
import { forgotPasswordSchema, type ForgotPasswordValues } from "./schemas";
import { applyServerErrors, formErrorMessage } from "./serverErrors";
import { TextField } from "./TextField";

const linkClass =
  "flex min-h-11 items-center text-primary underline-offset-4 hover:underline text-sm";

export function ForgotPasswordForm() {
  const forgot = useForgotPassword();
  const [formError, setFormError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const form = useForm<ForgotPasswordValues>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email: "" },
  });

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await forgot.mutateAsync(values);
      setSent(true);
    } catch (err) {
      if (!applyServerErrors(form, err)) setFormError(formErrorMessage(err));
    }
  });

  if (sent) {
    return (
      <AuthCard title="Check your email">
        <p role="status">If an account exists for that email, we&apos;ve sent a reset link.</p>
        <Link to="/sign-in" className={linkClass}>
          Back to sign in
        </Link>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Reset your password" description="We'll email you a link to set a new one.">
      <form onSubmit={(e) => void submit(e)} noValidate className="flex flex-col gap-4">
        {formError ? (
          <Alert variant="destructive">
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}
        <TextField
          id="email"
          label="Email"
          type="email"
          inputMode="email"
          autoComplete="email"
          error={form.formState.errors.email?.message}
          {...form.register("email")}
        />
        <Button type="submit" className="w-full" disabled={forgot.isPending}>
          {forgot.isPending ? "Sending…" : "Send reset link"}
        </Button>
      </form>
      <Link to="/sign-in" className={linkClass}>
        Back to sign in
      </Link>
    </AuthCard>
  );
}
