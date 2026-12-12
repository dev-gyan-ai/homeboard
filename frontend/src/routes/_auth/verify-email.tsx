import { createFileRoute } from "@tanstack/react-router";
import { useFragmentToken } from "@/features/auth/useFragmentToken";
import { VerifyEmailStatus } from "@/features/auth/VerifyEmailStatus";

export const Route = createFileRoute("/_auth/verify-email")({
  component: VerifyEmailPage,
});

function VerifyEmailPage() {
  const token = useFragmentToken();
  return <VerifyEmailStatus token={token} />;
}
