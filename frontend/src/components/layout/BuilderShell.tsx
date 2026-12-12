import { useState, type ReactNode } from "react";
import { useRouteContext, useRouter } from "@tanstack/react-router";
import { LogOutIcon, MenuIcon } from "lucide-react";
import { NavLinks } from "@/components/layout/NavLinks";
import { EmailVerificationBanner } from "@/features/auth/EmailVerificationBanner";
import { useSignOut } from "@/features/auth/hooks";
import { useCurrentOrg } from "@/features/orgs/hooks";
import { OrgSwitcher } from "@/features/orgs/OrgSwitcher";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";

export function BuilderShell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const router = useRouter();
  const signOut = useSignOut();
  const { me, current: loaded } = useRouteContext({ from: "/_builder" });
  // The guard loaded it; the query keeps the name, role and permissions fresh.
  const current = useCurrentOrg().data ?? loaded;

  const onSignOut = () => {
    signOut.mutate(undefined, {
      onSettled: () => {
        router.history.push("/sign-in");
      },
    });
  };

  return (
    <div className="flex min-h-dvh">
      <aside className="hidden w-60 shrink-0 border-r p-4 md:block">
        <p className="mb-4 px-3 text-lg font-semibold">HomeBoard</p>
        <NavLinks label="Main navigation" />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-2 border-b px-4 py-2">
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open menu">
                <MenuIcon />
              </Button>
            </SheetTrigger>
            <SheetContent>
              <SheetHeader>
                <SheetTitle>HomeBoard</SheetTitle>
                <SheetDescription className="sr-only">Site navigation</SheetDescription>
              </SheetHeader>
              <OrgSwitcher
                current={current}
                memberships={me.memberships}
                className="px-3"
                onSwitched={() => {
                  setOpen(false);
                }}
              />
              <NavLinks
                label="Mobile navigation"
                onNavigate={() => {
                  setOpen(false);
                }}
              />
            </SheetContent>
          </Sheet>
          <OrgSwitcher current={current} memberships={me.memberships} className="min-w-0" />
          <Input
            disabled
            placeholder="Search (coming soon)"
            aria-label="Search (coming soon)"
            className="ml-auto hidden max-w-sm md:flex"
          />
          <Button
            variant="ghost"
            className="shrink-0 max-md:ml-auto max-md:px-3"
            onClick={onSignOut}
            disabled={signOut.isPending}
          >
            <LogOutIcon />
            <span className="max-sm:sr-only">Sign out</span>
          </Button>
        </header>
        <EmailVerificationBanner />
        <main className="min-w-0 flex-1 p-4">{children}</main>
      </div>
    </div>
  );
}
