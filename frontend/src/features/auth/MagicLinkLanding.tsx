import { useRef } from "react";
import { Link, useRouter } from "@tanstack/react-router";
import { Loader2Icon } from "lucide-react";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "./AuthCard";
import { useConsumeMagicLink } from "./magicLink";
import { safeRedirect } from "./redirect";
import { tokenErrorMessage } from "./tokenErrors";

const TOKEN_CODES = new Set(["token_used", "token_expired", "token_invalid"]);

/** A used, expired or invalid link can never work again: Continue is replaced by "new link". */
function isDeadLink(err: unknown): boolean {
  return err instanceof ApiError && err.code !== undefined && TOKEN_CODES.has(err.code);
}

function NewLinkButton() {
  return (
    <Button asChild className="w-full">
      <Link to="/sign-in-link">Email me a new link</Link>
    </Button>
  );
}

/**
 * The emailed sign-in link lands here. Opening the page makes no API call (mail scanners that
 * open links must not use them up); only pressing Continue consumes the token.
 */
export function MagicLinkLanding({ token }: { token: string | undefined }) {
  const consume = useConsumeMagicLink();
  const router = useRouter();
  // Disabling the button is not enough on its own: two clicks can land before the re-render.
  const inFlight = useRef(false);

  if (!token) {
    return (
      <AuthCard title="Sign in to HomeBoard">
        <p>Open the link from your email again.</p>
        <NewLinkButton />
      </AuthCard>
    );
  }

  if (consume.isError && isDeadLink(consume.error)) {
    return (
      <AuthCard title="Sign in to HomeBoard">
        <Alert variant="destructive">
          <AlertDescription>{tokenErrorMessage(consume.error)}</AlertDescription>
        </Alert>
        <NewLinkButton />
      </AuthCard>
    );
  }

  const onContinue = () => {
    if (inFlight.current) return;
    inFlight.current = true;
    consume.mutate(token, {
      onSuccess: (data) => {
        // The S0-007 guards on the target route decide where a user without a company goes.
        void router.navigate({ href: safeRedirect(data.redirect), replace: true });
      },
      onError: () => {
        // Only a failure that leaves the link usable (network, server) allows another try.
        inFlight.current = false;
      },
    });
  };

  // Pending until the navigation replaces this page.
  const busy = consume.isPending || consume.isSuccess;
  return (
    <AuthCard title="Sign in to HomeBoard" description="Press Continue to finish signing in.">
      {consume.isError ? (
        <Alert variant="destructive">
          <AlertDescription>Something went wrong. Please try again.</AlertDescription>
        </Alert>
      ) : null}
      <Button type="button" className="w-full" disabled={busy} onClick={onContinue}>
        {busy ? (
          <>
            <Loader2Icon className="animate-spin" aria-hidden="true" />
            <span role="status">Signing you in…</span>
          </>
        ) : (
          "Continue"
        )}
      </Button>
    </AuthCard>
  );
}
