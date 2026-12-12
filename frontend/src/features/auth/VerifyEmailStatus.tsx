import { useEffect, useRef } from "react";
import { Link } from "@tanstack/react-router";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { AuthCard } from "./AuthCard";
import { useVerifyEmail } from "./hooks";
import { tokenErrorMessage } from "./tokenErrors";

const linkClass =
  "flex min-h-11 items-center text-primary underline-offset-4 hover:underline text-sm";

/** Submits the emailed token once on mount, then shows pending, success or the error. */
export function VerifyEmailStatus({ token }: { token: string | undefined }) {
  const verify = useVerifyEmail();
  const submitted = useRef(false);

  useEffect(() => {
    if (!token || submitted.current) return;
    submitted.current = true;
    verify.mutate({ token });
  }, [token, verify]);

  if (!token || verify.isError) {
    return (
      <AuthCard title="Can't verify email">
        <Alert variant="destructive">
          <AlertDescription>
            {verify.isError ? tokenErrorMessage(verify.error) : "This link isn't valid."}
          </AlertDescription>
        </Alert>
        <Link to="/sign-in" className={linkClass}>
          Sign in to request a new link
        </Link>
      </AuthCard>
    );
  }

  if (verify.isSuccess) {
    return (
      <AuthCard title="Email verified">
        <p role="status">Thanks, your email address is verified.</p>
        <Link to="/" className={linkClass}>
          Continue
        </Link>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Verifying your email">
      <p role="status">Verifying…</p>
    </AuthCard>
  );
}
