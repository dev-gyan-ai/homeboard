import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "./AuthCard";
import { useRequestMagicLink } from "./magicLink";
import { signInLinkSchema, type SignInLinkValues } from "./schemas";
import { applyServerErrors } from "./serverErrors";
import { TextField } from "./TextField";

const linkClass =
  "flex min-h-11 items-center text-primary underline-offset-4 hover:underline text-sm";

function requestErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 429) {
    const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
    return `Too many requests. Try again in ${String(minutes)} ${minutes === 1 ? "minute" : "minutes"}.`;
  }
  return "Something went wrong. Please try again.";
}

/** "Email me a sign-in link": the confirmation is the same whether or not the account exists. */
export function SignInLinkForm({
  redirect,
  email,
}: {
  redirect?: string | undefined;
  email?: string | undefined;
}) {
  const request = useRequestMagicLink();
  const [formError, setFormError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const form = useForm<SignInLinkValues>({
    resolver: zodResolver(signInLinkSchema),
    defaultValues: { email: email ?? "" },
  });

  const submit = form.handleSubmit(async (values) => {
    setFormError(null);
    try {
      await request.mutateAsync({ email: values.email, redirect });
      setSent(true);
    } catch (err) {
      if (!applyServerErrors(form, err)) setFormError(requestErrorMessage(err));
    }
  });

  const search = redirect ? { redirect } : {};

  if (sent) {
    return (
      <AuthCard title="Check your email">
        <div role="status" className="flex flex-col gap-2">
          <p>Check your email for a sign-in link.</p>
          <p className="text-sm text-muted-foreground">
            If an account exists for that address, the link arrives in a minute or two. It works
            once and expires soon.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          className="w-full"
          onClick={() => {
            request.reset();
            setSent(false);
          }}
        >
          Send another link
        </Button>
        <Link to="/sign-in" search={search} className={linkClass}>
          Back to sign in
        </Link>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Email me a sign-in link"
      description="No password needed. The link works once."
    >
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
        <Button type="submit" className="w-full" disabled={request.isPending}>
          {request.isPending ? "Sending…" : "Email me a link"}
        </Button>
      </form>
      <Link to="/sign-in" search={search} className={linkClass}>
        Back to sign in
      </Link>
    </AuthCard>
  );
}
