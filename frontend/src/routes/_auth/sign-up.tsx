import { createFileRoute } from "@tanstack/react-router";
import { redirectIfSignedIn } from "@/features/auth/guards";
import { SignUpForm } from "@/features/auth/SignUpForm";
import { useGoAfterAuth } from "@/features/auth/useGoAfterAuth";

export const Route = createFileRoute("/_auth/sign-up")({
  validateSearch: (search: Record<string, unknown>): { redirect?: string } =>
    typeof search["redirect"] === "string" ? { redirect: search["redirect"] } : {},
  beforeLoad: ({ context, search }) => redirectIfSignedIn(context.queryClient, search.redirect),
  component: SignUpPage,
});

function SignUpPage() {
  const { redirect } = Route.useSearch();
  const goAfterAuth = useGoAfterAuth(redirect);
  return <SignUpForm redirect={redirect} onSignedIn={goAfterAuth} />;
}
