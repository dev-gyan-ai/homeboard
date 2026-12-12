import { Link } from "@tanstack/react-router";
import { Loader2Icon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { AuthCard } from "@/features/auth/AuthCard";
import { roleLabel } from "./permissions";
import type { Membership } from "./queries";
import { useSwitchAndGo } from "./switching";

/** Shown when the user belongs to several organizations and none is remembered (AC5). */
export function SelectOrganization({
  memberships,
  redirect,
}: {
  memberships: Membership[];
  redirect: string | undefined;
}) {
  const { go, isPending, pendingId } = useSwitchAndGo();

  return (
    <AuthCard title="Choose a company" description="Pick the company you want to work in.">
      {memberships.length === 0 ? (
        <p className="text-sm text-muted-foreground">You aren't part of a company yet.</p>
      ) : (
        <ul className="flex flex-col gap-2" aria-busy={isPending}>
          {memberships.map((m) => {
            const opening = isPending && pendingId === m.organization_id;
            return (
              <li key={m.organization_id}>
                <Button
                  variant="outline"
                  size="lg"
                  className="h-auto min-h-14 w-full justify-between py-2 text-left whitespace-normal"
                  disabled={isPending}
                  onClick={() => {
                    go(m.organization_id, redirect);
                  }}
                >
                  <span className="flex min-w-0 flex-col">
                    <span className="font-semibold break-words">{m.organization_name}</span>
                    <span className="text-xs font-normal text-muted-foreground">
                      {roleLabel(m.role)}
                    </span>
                  </span>
                  {opening ? <Loader2Icon className="animate-spin" aria-label="Opening" /> : null}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
      <Link
        to="/onboarding/company"
        className="flex min-h-11 items-center text-sm text-primary underline-offset-4 hover:underline"
      >
        Create a new company
      </Link>
    </AuthCard>
  );
}
