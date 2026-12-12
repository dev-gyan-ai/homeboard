import type { ReactNode } from "react";
import { useRouter } from "@tanstack/react-router";
import { LogOutIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useSignOut } from "@/features/auth/hooks";

/** Signed-in pages that need no organization: a minimal header with sign-out. */
export function AccountLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const signOut = useSignOut();
  const onSignOut = () => {
    signOut.mutate(undefined, {
      onSettled: () => {
        router.history.push("/sign-in");
      },
    });
  };
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex items-center gap-2 border-b px-4 py-2">
        <span className="text-lg font-semibold">HomeBoard</span>
        <Button
          variant="ghost"
          className="ml-auto"
          onClick={onSignOut}
          disabled={signOut.isPending}
        >
          <LogOutIcon />
          Sign out
        </Button>
      </header>
      <main className="flex flex-1 justify-center px-4 py-8">
        <div className="w-full max-w-sm">{children}</div>
      </main>
    </div>
  );
}
