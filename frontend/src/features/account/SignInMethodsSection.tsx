import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { authConfigQuery } from "@/features/auth/authConfig";
import { oidcStartHref, providerLabel } from "@/features/auth/oidc";
import { formErrorMessage } from "@/features/auth/serverErrors";
import {
  signInMethodsQuery,
  useRemovePassword,
  useUnlinkIdentity,
  type SignInMethods,
} from "@/features/auth/signInMethods";
import { GoogleButton } from "@/features/auth/SocialButtons";

export const ACCOUNT_SETTINGS_PATH = "/settings/account";

const TITLE_ID = "sign-in-methods-title";

const ONLY_METHOD_HINT =
  "This is your only way to sign in, so it can't be removed. Set a password or link another account first.";

function removeErrorMessage(err: unknown, gone: string): string {
  if (err instanceof ApiError && err.status === 422 && err.code === "last_sign_in_method") {
    return "You can't remove your only way to sign in. Set a password or link another account first.";
  }
  if (err instanceof ApiError && err.status === 404) return gone;
  return formErrorMessage(err);
}

function linkedOn(createdAt: string): string {
  const date = new Date(createdAt);
  if (Number.isNaN(date.getTime())) return "";
  return `Linked ${new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date)}`;
}

/** One sign-in method with an inline "are you sure" step before removing it. */
function MethodRow({
  id,
  title,
  detail,
  canRemove,
  pending,
  onRemove,
}: {
  id: string;
  title: string;
  detail: string[];
  canRemove: boolean;
  pending: boolean;
  onRemove: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const removeRef = useRef<HTMLButtonElement>(null);
  const hintId = `${id}-hint`;
  const promptId = `${id}-confirm`;

  return (
    <li className="flex flex-col gap-2 border-b py-3 last:border-b-0">
      <div className="flex min-w-0 items-center gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{title}</p>
          {detail.map((line) => (
            <p key={line} className="truncate text-sm text-muted-foreground">
              {line}
            </p>
          ))}
        </div>
        {confirming ? null : (
          <Button
            ref={removeRef}
            variant="outline"
            disabled={!canRemove || pending}
            aria-describedby={canRemove ? undefined : hintId}
            aria-label={`Remove ${title}`}
            onClick={() => {
              setConfirming(true);
            }}
          >
            Remove
          </Button>
        )}
      </div>
      {canRemove ? null : (
        <p id={hintId} className="text-sm text-muted-foreground">
          {ONLY_METHOD_HINT}
        </p>
      )}
      {confirming ? (
        <div role="group" aria-labelledby={promptId} className="flex flex-col gap-2">
          <p id={promptId} className="text-sm">
            Remove {title}? You won't be able to sign in with it anymore.
          </p>
          <div className="flex gap-2">
            <Button
              variant="destructive"
              className="flex-1"
              disabled={pending}
              onClick={() => {
                setConfirming(false);
                onRemove();
              }}
            >
              {pending ? "Removing…" : "Yes, remove"}
            </Button>
            <Button
              variant="outline"
              className="flex-1"
              // Focus lands on the safe choice when the question appears.
              autoFocus
              onClick={() => {
                setConfirming(false);
                requestAnimationFrame(() => removeRef.current?.focus());
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
    </li>
  );
}

function MethodsList({ methods }: { methods: SignInMethods }) {
  const config = useQuery(authConfigQuery);
  const unlink = useUnlinkIdentity();
  const removePassword = useRemovePassword();
  const [actionError, setActionError] = useState<string | null>(null);

  const count = (methods.has_password ? 1 : 0) + methods.identities.length;
  const canRemove = count > 1;
  const pending = unlink.isPending || removePassword.isPending;
  const linkable = (config.data?.providers ?? []).filter(
    // Apple is deferred: only Google has a button for now.
    (p) => p === "google" && !methods.identities.some((i) => i.provider === p),
  );

  const removed = (message: string) => {
    toast.success(message);
    // The removed row's button is gone: keep keyboard users in the section.
    document.getElementById(TITLE_ID)?.focus();
  };

  const onUnlink = (identityId: string, label: string) => {
    setActionError(null);
    unlink.mutate(identityId, {
      onSuccess: () => {
        removed(`${label} was removed from your sign-in methods.`);
      },
      onError: (err) => {
        setActionError(removeErrorMessage(err, "That sign-in method was already removed."));
      },
    });
  };

  const onRemovePassword = () => {
    setActionError(null);
    removePassword.mutate(undefined, {
      onSuccess: () => {
        removed("Your password was removed. Your other devices were signed out.");
      },
      onError: (err) => {
        setActionError(removeErrorMessage(err, "There's no password to remove."));
      },
    });
  };

  return (
    <>
      {actionError ? (
        <Alert variant="destructive">
          <AlertDescription>{actionError}</AlertDescription>
        </Alert>
      ) : null}
      {count === 0 ? (
        <p className="text-sm text-muted-foreground">No sign-in methods yet.</p>
      ) : (
        <ul aria-label="Sign-in methods">
          {methods.has_password ? (
            <MethodRow
              id="method-password"
              title="Password"
              detail={["Sign in with your email and password."]}
              canRemove={canRemove}
              pending={pending}
              onRemove={onRemovePassword}
            />
          ) : null}
          {methods.identities.map((identity) => {
            const label = providerLabel(identity.provider) ?? identity.provider;
            return (
              <MethodRow
                key={identity.id}
                id={`method-${identity.id}`}
                title={label}
                detail={[identity.email ?? "No email shared", linkedOn(identity.created_at)].filter(
                  Boolean,
                )}
                canRemove={canRemove}
                pending={pending}
                onRemove={() => {
                  onUnlink(identity.id, label);
                }}
              />
            );
          })}
        </ul>
      )}
      {linkable.includes("google") ? (
        <GoogleButton
          href={oidcStartHref("google", { redirect: ACCOUNT_SETTINGS_PATH, intent: "link" })}
        >
          Link Google account
        </GoogleButton>
      ) : null}
    </>
  );
}

export function SignInMethodsSection() {
  const query = useQuery(signInMethodsQuery);
  return (
    <Card>
      <CardHeader>
        <h2 id={TITLE_ID} tabIndex={-1} className="leading-none font-semibold outline-none">
          Sign-in methods
        </h2>
        <CardDescription>The ways you can sign in to your account.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {query.isPending ? (
          <p role="status" className="text-sm text-muted-foreground">
            Loading sign-in methods…
          </p>
        ) : query.isError ? (
          <Alert variant="destructive">
            <AlertDescription className="flex flex-col items-start gap-2">
              <span>We couldn't load your sign-in methods.</span>
              <Button
                variant="outline"
                onClick={() => {
                  void query.refetch();
                }}
              >
                Try again
              </Button>
            </AlertDescription>
          </Alert>
        ) : (
          <MethodsList methods={query.data} />
        )}
      </CardContent>
    </Card>
  );
}
