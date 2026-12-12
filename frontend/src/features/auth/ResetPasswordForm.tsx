import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "./AuthCard";
import { useResetPassword } from "./hooks";
import { resetPasswordSchema, type ResetPasswordValues } from "./schemas";
import { applyServerErrors, formErrorMessage } from "./serverErrors";
import { tokenErrorMessage } from "./tokenErrors";
import { TextField } from "./TextField";

const linkClass =
  "flex min-h-11 items-center text-primary underline-offset-4 hover:underline text-sm";

export function ResetPasswordForm({ token }: { token: string | undefined }) {
  const reset = useResetPassword();
  const [formError, setFormError] = useState<string | null>(null);
  const [tokenError, setTokenError] = useState<string | null>(
    token ? null : "This link isn't valid.",
  );
  const [done, setDone] = useState(false);
  const form = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { newPassword: "" },
  });

  const submit = form.handleSubmit(async (values) => {
    if (!token) return;
    setFormError(null);
    try {
      await reset.mutateAsync({ token, new_password: values.newPassword });
      setDone(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) {
        setTokenError(tokenErrorMessage(err));
      } else if (!applyServerErrors(form, err, { new_password: "newPassword" })) {
        setFormError(formErrorMessage(err));
      }
    }
  });

  if (done) {
    return (
      <AuthCard title="Password updated">
        <p role="status">Your password was changed. Sign in with your new password.</p>
        <Button asChild className="w-full">
          <Link to="/sign-in">Sign in</Link>
        </Button>
      </AuthCard>
    );
  }

  if (tokenError) {
    return (
      <AuthCard title="Can't reset password">
        <Alert variant="destructive">
          <AlertDescription>{tokenError}</AlertDescription>
        </Alert>
        <Link to="/forgot-password" className={linkClass}>
          Request a new link
        </Link>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Choose a new password">
      <form onSubmit={(e) => void submit(e)} noValidate className="flex flex-col gap-4">
        {formError ? (
          <Alert variant="destructive">
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}
        <TextField
          id="new-password"
          label="New password"
          type="password"
          autoComplete="new-password"
          hint="At least 10 characters."
          error={form.formState.errors.newPassword?.message}
          {...form.register("newPassword")}
        />
        <Button type="submit" className="w-full" disabled={reset.isPending}>
          {reset.isPending ? "Saving…" : "Set new password"}
        </Button>
      </form>
    </AuthCard>
  );
}
