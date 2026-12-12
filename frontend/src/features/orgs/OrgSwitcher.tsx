import { CheckIcon, ChevronsUpDownIcon } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { roleLabel } from "./permissions";
import type { CurrentOrg, Membership } from "./queries";
import { useSwitchAndGo } from "./switching";

/** Organization name over the user's role in it (AC10). */
export function OrgIdentity({ current, className }: { current: CurrentOrg; className?: string }) {
  return (
    <span className={cn("flex min-w-0 flex-col text-left leading-tight", className)}>
      <span className="truncate font-semibold">{current.name}</span>
      <span className="truncate text-xs text-muted-foreground">{roleLabel(current.role)}</span>
    </span>
  );
}

/**
 * The active organization; with more than one membership, a menu to switch (same routine as
 * /select-organization). After a switch the app opens that company's home.
 */
export function OrgSwitcher({
  current,
  memberships,
  onSwitched,
  className,
}: {
  current: CurrentOrg;
  memberships: Membership[];
  onSwitched?: () => void;
  className?: string;
}) {
  const { go, isPending } = useSwitchAndGo();

  if (memberships.length < 2) {
    return <OrgIdentity current={current} className={className} />;
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className={cn(
          "flex min-h-11 min-w-0 items-center gap-2 rounded-md px-2 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50",
          className,
        )}
        aria-label={`Switch company. Current: ${current.name}, ${roleLabel(current.role)}`}
        disabled={isPending}
      >
        <OrgIdentity current={current} />
        <ChevronsUpDownIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuLabel>Switch company</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {memberships.map((m) => {
          const active = m.organization_id === current.id;
          return (
            <DropdownMenuItem
              key={m.organization_id}
              aria-current={active ? "true" : undefined}
              onSelect={() => {
                if (!active) go(m.organization_id, "/", onSwitched);
              }}
            >
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate font-medium">{m.organization_name}</span>
                <span className="truncate text-xs text-muted-foreground">{roleLabel(m.role)}</span>
              </span>
              {active ? <CheckIcon aria-hidden /> : null}
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
