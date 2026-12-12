import { createFileRoute } from "@tanstack/react-router";
import { ResetPasswordForm } from "@/features/auth/ResetPasswordForm";
import { useFragmentToken } from "@/features/auth/useFragmentToken";

export const Route = createFileRoute("/_auth/reset-password")({
  component: ResetPasswordPage,
});

function ResetPasswordPage() {
  const token = useFragmentToken();
  return <ResetPasswordForm token={token} />;
}
