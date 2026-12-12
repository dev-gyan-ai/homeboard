import { createFileRoute } from "@tanstack/react-router";
import { DevLoginPanel } from "@/features/auth/DevLoginPanel";
import { redirectIfSignedIn } from "@/features/auth/guards";
import { useGoAfterAuth } from "@/features/auth/useGoAfterAuth";
import { SignInForm } from "@/features/auth/SignInForm";

interface SignInSearch {
  redirect?: string;
  error?: string;
}

export const Route = createFileRoute("/_auth/sign-in")({
  validateSearch: (search: Record<string, unknown>): SignInSearch => ({
    ...(typeof search["redirect"] === "string" ? { redirect: search["redirect"] } : {}),
    ...(typeof search["error"] === "string" ? { error: search["error"] } : {}),
  }),
  beforeLoad: ({ context, search }) => redirectIfSignedIn(context.queryClient, search.redirect),
  component: SignInPage,
});

function SignInPage() {
  const { redirect, error } = Route.useSearch();
  const goAfterAuth = useGoAfterAuth(redirect);
  return (
    <div className="flex flex-col gap-4">
      <SignInForm
        redirect={redirect}
        notice={error ? "Sign in didn't complete. Please try again." : undefined}
        onSuccess={goAfterAuth}
      />
      <DevLoginPanel onSuccess={goAfterAuth} />
    </div>
  );
}
