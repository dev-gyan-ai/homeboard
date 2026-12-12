import { createFileRoute } from "@tanstack/react-router";
import { SignInLinkForm } from "@/features/auth/SignInLinkForm";

interface SignInLinkSearch {
  redirect?: string;
  email?: string;
}

// Public, like the other emailed-link screens: no "already signed in" redirect, so a signed-in
// visitor can still ask for a link to another account.
export const Route = createFileRoute("/_auth/sign-in-link")({
  validateSearch: (search: Record<string, unknown>): SignInLinkSearch => ({
    ...(typeof search["redirect"] === "string" ? { redirect: search["redirect"] } : {}),
    ...(typeof search["email"] === "string" ? { email: search["email"] } : {}),
  }),
  component: SignInLinkPage,
});

function SignInLinkPage() {
  const { redirect, email } = Route.useSearch();
  return <SignInLinkForm redirect={redirect} email={email} />;
}
