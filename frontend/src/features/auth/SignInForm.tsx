import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "./AuthCard";
import { useSignIn } from "./hooks";
import { signInSchema, type SignInValues } from "./schemas";
import { applyServerErrors, formErrorMessage } from "./serverErrors";
import { SocialButtons } from "./SocialButtons";
import { TextField } from "./TextField";

export function SignInForm({
  redirect,
  notice,
  onSuccess,
}: {
  redirect?: string | undefined;
  notice?: string | undefined;
  onSuccess: () => void;
}) {
  const signIn = useSignIn();
  const [formError, setFormError] = useState<string | null>(null);
  const form = useForm<SignInValues>({
    resolver: zodResolver(signInSchema),
    defaultValues: { email: "", password: "" },
  });
  const { errors } = form.formState;

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await signIn.mutateAsync(values);
      onSuccess();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setFormError("Email or password is incorrect.");
      } else if (!applyServerErrors(form, err)) {
        setFormError(formErrorMessage(err));
      }
    }
  });

  const search = redirect ? { redirect } : {};
  return (
    <AuthCard title="Sign in" description="Welcome back.">
      {notice ? (
        <Alert>
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      ) : null}
      <SocialButtons redirect={redirect} />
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
          error={errors.email?.message}
          {...form.register("email")}
        />
        <TextField
          id="password"
          label="Password"
          type="password"
          autoComplete="current-password"
          error={errors.password?.message}
          {...form.register("password")}
        />
        <Button type="submit" className="w-full" disabled={signIn.isPending}>
          {signIn.isPending ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <div className="flex flex-col gap-1 text-sm">
        <Link
          to="/sign-in-link"
          search={search}
          className="flex min-h-11 items-center text-primary underline-offset-4 hover:underline"
        >
          Email me a sign-in link
        </Link>
        <Link
          to="/forgot-password"
          className="flex min-h-11 items-center text-primary underline-offset-4 hover:underline"
        >
          Forgot your password?
        </Link>
        <Link
          to="/sign-up"
          search={search}
          className="flex min-h-11 items-center text-primary underline-offset-4 hover:underline"
        >
          Create an account
        </Link>
      </div>
    </AuthCard>
  );
}
