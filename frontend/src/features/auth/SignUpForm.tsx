import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "./AuthCard";
import { useSignUp } from "./hooks";
import { signUpSchema, type SignUpValues } from "./schemas";
import { applyServerErrors, formErrorMessage } from "./serverErrors";
import { SocialButtons } from "./SocialButtons";
import { TextField } from "./TextField";

const linkClass =
  "flex min-h-11 items-center text-primary underline-offset-4 hover:underline text-sm";

export function SignUpForm({
  redirect,
  onSignedIn,
}: {
  redirect?: string | undefined;
  onSignedIn: () => void;
}) {
  const signUp = useSignUp();
  const [formError, setFormError] = useState<string | null>(null);
  const [checkEmail, setCheckEmail] = useState(false);
  const form = useForm<SignUpValues>({
    resolver: zodResolver(signUpSchema),
    defaultValues: { name: "", email: "", password: "" },
  });
  const { errors } = form.formState;

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      const result = await signUp.mutateAsync(values);
      if (result.status === "signed_in") onSignedIn();
      else setCheckEmail(true);
    } catch (err) {
      if (!applyServerErrors(form, err)) setFormError(formErrorMessage(err));
    }
  });

  if (checkEmail) {
    return (
      <AuthCard title="Check your inbox">
        <p role="status">Check your inbox to continue.</p>
        <Link to="/sign-in" search={redirect ? { redirect } : {}} className={linkClass}>
          Back to sign in
        </Link>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Create your account" description="Start managing your projects.">
      <SocialButtons redirect={redirect} />
      <form onSubmit={(e) => void submit(e)} noValidate className="flex flex-col gap-4">
        {formError ? (
          <Alert variant="destructive">
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}
        <TextField
          id="name"
          label="Name"
          autoComplete="name"
          error={errors.name?.message}
          {...form.register("name")}
        />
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
          autoComplete="new-password"
          hint="At least 10 characters."
          error={errors.password?.message}
          {...form.register("password")}
        />
        <Button type="submit" className="w-full" disabled={signUp.isPending}>
          {signUp.isPending ? "Creating account…" : "Create account"}
        </Button>
      </form>
      <Link to="/sign-in" search={redirect ? { redirect } : {}} className={linkClass}>
        Already have an account? Sign in
      </Link>
    </AuthCard>
  );
}
