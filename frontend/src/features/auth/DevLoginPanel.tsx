import { useQuery } from "@tanstack/react-query";
import { Loader2Icon } from "lucide-react";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { authConfigQuery } from "./authConfig";
import { useDevLogin, useDevLoginUsers, type DevLoginUser } from "./magicLink";

function devLoginErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 404) {
    return "That user is no longer available, or dev login is turned off.";
  }
  return "Couldn't sign in as that user. Please try again.";
}

function UserButton({
  user,
  pending,
  disabled,
  onPick,
}: {
  user: DevLoginUser;
  pending: boolean;
  disabled: boolean;
  onPick: () => void;
}) {
  return (
    <Button
      type="button"
      variant="outline"
      className="h-auto min-h-11 w-full justify-start py-2 text-left whitespace-normal"
      disabled={disabled}
      onClick={onPick}
    >
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="font-medium">{user.name}</span>
        <span className="break-all text-muted-foreground">{user.email}</span>
        {user.organizations.length > 0 ? (
          <span className="text-xs text-muted-foreground">{user.organizations.join(", ")}</span>
        ) : null}
      </span>
      {pending ? <Loader2Icon className="animate-spin" aria-label="Signing in" /> : null}
    </Button>
  );
}

/**
 * The local "Log in as…" shortcut (S0-009 AC7). Renders nothing unless GET /auth/config says
 * dev login is on; a failed config request also hides it, so the sign-in page still works.
 */
export function DevLoginPanel({ onSuccess }: { onSuccess: () => void }) {
  const config = useQuery(authConfigQuery);
  const enabled = config.data?.dev_login === true;
  const users = useDevLoginUsers(enabled);
  const login = useDevLogin();

  if (!enabled) return null;

  const pick = (userId: string) => {
    if (login.isPending) return;
    login.mutate(userId, { onSuccess });
  };

  return (
    <Card role="region" aria-labelledby="dev-login-title">
      <CardHeader>
        <h2 id="dev-login-title" className="text-lg leading-none font-semibold">
          Log in as…
        </h2>
        <CardDescription>Local development only.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {login.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{devLoginErrorMessage(login.error)}</AlertDescription>
          </Alert>
        ) : null}
        {users.isPending ? <p role="status">Loading users…</p> : null}
        {users.isError ? (
          <Alert variant="destructive">
            <AlertDescription className="flex flex-col gap-2">
              <span>Couldn&apos;t load the users.</span>
              <Button type="button" variant="outline" onClick={() => void users.refetch()}>
                Try again
              </Button>
            </AlertDescription>
          </Alert>
        ) : null}
        {users.isSuccess && users.data.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No users yet. Run <code>make seed</code> to create some.
          </p>
        ) : null}
        {users.isSuccess && users.data.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {users.data.map((user) => (
              <li key={user.user_id}>
                <UserButton
                  user={user}
                  pending={login.isPending && login.variables === user.user_id}
                  disabled={login.isPending || login.isSuccess}
                  onPick={() => {
                    pick(user.user_id);
                  }}
                />
              </li>
            ))}
          </ul>
        ) : null}
      </CardContent>
    </Card>
  );
}
