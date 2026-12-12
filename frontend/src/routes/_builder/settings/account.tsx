import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { PasswordSection } from "@/features/account/PasswordSection";
import { SignInMethodsSection } from "@/features/account/SignInMethodsSection";
import { linkErrorMessage, providerLabel } from "@/features/auth/oidc";
import { signInMethodsQuery } from "@/features/auth/signInMethods";

// The provider round trip comes back here with ?linked=<provider> or ?error=<code>&provider=<p>.
interface AccountSearch {
  linked?: string;
  error?: string;
  provider?: string;
}

export const Route = createFileRoute("/_builder/settings/account")({
  validateSearch: (search: Record<string, unknown>): AccountSearch => ({
    ...(typeof search["linked"] === "string" ? { linked: search["linked"] } : {}),
    ...(typeof search["error"] === "string" ? { error: search["error"] } : {}),
    ...(typeof search["provider"] === "string" ? { provider: search["provider"] } : {}),
  }),
  component: AccountSettingsPage,
});

function AccountSettingsPage() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const methods = useQuery(signInMethodsQuery);
  // Read once: the URL is cleaned below so a reload doesn't repeat the message.
  const [linkError] = useState(() =>
    search.error ? linkErrorMessage(search.error, search.provider) : null,
  );

  useEffect(() => {
    if (search.linked !== undefined) {
      const label = providerLabel(search.linked);
      // A fixed id: React's dev double-run of effects shows one toast, not two.
      toast.success(label ? `${label} is now linked to your account.` : "Account linked.", {
        id: "account-linked",
      });
    }
    if (
      search.linked !== undefined ||
      search.error !== undefined ||
      search.provider !== undefined
    ) {
      void navigate({ search: {}, replace: true });
    }
  }, [search.linked, search.error, search.provider, navigate]);

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="text-2xl font-semibold">Account settings</h1>
      {linkError ? (
        <Alert variant="destructive">
          <AlertDescription>{linkError}</AlertDescription>
        </Alert>
      ) : null}
      <SignInMethodsSection />
      {methods.data ? (
        <PasswordSection
          key={String(methods.data.has_password)}
          hasPassword={methods.data.has_password}
        />
      ) : null}
    </div>
  );
}
