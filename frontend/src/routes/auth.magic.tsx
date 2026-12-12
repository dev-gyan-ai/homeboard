import { createFileRoute } from "@tanstack/react-router";
import { AuthLayout } from "@/components/layout/AuthLayout";
import { MagicLinkLanding } from "@/features/auth/MagicLinkLanding";
import { useFragmentToken } from "@/features/auth/useFragmentToken";

// Deliberately outside `_auth`-style guards: a signed-in visitor may open a link for another
// account. The token is read from the fragment and stripped from the address bar on load.
export const Route = createFileRoute("/auth/magic")({
  component: MagicLinkPage,
});

function MagicLinkPage() {
  const token = useFragmentToken();
  return (
    <AuthLayout>
      <MagicLinkLanding token={token} />
    </AuthLayout>
  );
}
