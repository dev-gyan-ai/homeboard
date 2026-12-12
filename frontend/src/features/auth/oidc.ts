import type { AuthConfig } from "./authConfig";
import { safeRedirect } from "./redirect";

export type OidcProvider = AuthConfig["providers"][number];
export type OidcIntent = "sign_in" | "link";

const PROVIDER_LABELS: Record<OidcProvider, string> = { google: "Google", apple: "Apple" };

/** The display name for a provider code from the URL; anything unknown is never echoed back. */
export function providerLabel(value: string | undefined): string | undefined {
  return value === "google" || value === "apple" ? PROVIDER_LABELS[value] : undefined;
}

/**
 * The one place that builds the social sign-in start URL. It's a top-level browser navigation
 * (an `<a href>`), not a fetch call: the provider round trip has to leave the app, so the route is
 * deliberately outside the OpenAPI schema and the generated client (ticket S0-008).
 */
export function oidcStartHref(
  provider: OidcProvider,
  { redirect, intent }: { redirect?: string | undefined; intent: OidcIntent },
): string {
  const query = new URLSearchParams({ redirect: safeRedirect(redirect), intent });
  return `/api/v1/auth/oidc/${provider}/start?${query.toString()}`;
}

/** Friendly text for `/sign-in?error=<code>&provider=<p>` (the callback never sends raw text). */
export function signInErrorMessage(code: string, provider: string | undefined): string {
  const label = providerLabel(provider);
  switch (code) {
    case "oidc_cancelled":
      return "Sign-in was cancelled.";
    case "oidc_failed":
      return label
        ? `We couldn't sign you in with ${label}. Please try again.`
        : "We couldn't sign you in. Please try again.";
    case "oidc_account_exists":
      return label
        ? `An account with this email already exists. Sign in with your password, then link ${label} in account settings.`
        : "An account with this email already exists. Sign in with your password, then link this account in account settings.";
    case "identity_in_use":
      return label
        ? `That ${label} account is already linked to another user.`
        : "That account is already linked to another user.";
    case "rate_limited":
      return "Too many sign-in attempts. Wait a few minutes and try again.";
    default:
      return "Sign in didn't complete. Please try again.";
  }
}

/** Friendly text for `/settings/account?error=<code>&provider=<p>` after a link attempt. */
export function linkErrorMessage(code: string, provider: string | undefined): string {
  const label = providerLabel(provider);
  switch (code) {
    case "identity_in_use":
      return label
        ? `That ${label} account is already linked to another user.`
        : "That account is already linked to another user.";
    case "oidc_cancelled":
      return label ? `Linking ${label} was cancelled.` : "Linking was cancelled.";
    case "oidc_failed":
      return label
        ? `We couldn't link ${label}. Please try again.`
        : "We couldn't link that account. Please try again.";
    case "session_expired":
      return "Your session timed out. Please try linking again.";
    case "rate_limited":
      return "Too many sign-in attempts. Wait a few minutes and try again.";
    default:
      return "Linking didn't complete. Please try again.";
  }
}
