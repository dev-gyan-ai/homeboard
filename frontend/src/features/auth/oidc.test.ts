import { linkErrorMessage, oidcStartHref, providerLabel, signInErrorMessage } from "./oidc";

describe("oidcStartHref", () => {
  it("builds the start URL with the redirect and intent encoded", () => {
    const href = oidcStartHref("google", { redirect: "/projects?tab=open", intent: "sign_in" });
    const url = new URL(href, "http://app.example");
    expect(url.pathname).toBe("/api/v1/auth/oidc/google/start");
    expect(url.searchParams.get("redirect")).toBe("/projects?tab=open");
    expect(url.searchParams.get("intent")).toBe("sign_in");
    expect(href.startsWith("/api/v1/auth/oidc/google/start?")).toBe(true);
  });

  it("uses / when there is no redirect", () => {
    const url = new URL(oidcStartHref("google", { intent: "link" }), "http://app.example");
    expect(url.searchParams.get("redirect")).toBe("/");
    expect(url.searchParams.get("intent")).toBe("link");
  });

  it.each(["https://evil.example/x", "//evil.example", "/\\evil.example", "javascript:alert(1)"])(
    "never passes an off-site redirect (%s)",
    (redirect) => {
      const url = new URL(oidcStartHref("google", { redirect, intent: "sign_in" }), "http://a.b");
      expect(url.searchParams.get("redirect")).toBe("/");
    },
  );
});

describe("provider labels", () => {
  it("names known providers and never echoes an unknown value", () => {
    expect(providerLabel("google")).toBe("Google");
    expect(providerLabel("apple")).toBe("Apple");
    expect(providerLabel("<script>")).toBeUndefined();
    expect(providerLabel(undefined)).toBeUndefined();
  });
});

describe("signInErrorMessage (AC9)", () => {
  it.each([
    ["oidc_cancelled", "google", "Sign-in was cancelled."],
    ["oidc_failed", "google", "We couldn't sign you in with Google. Please try again."],
    [
      "oidc_account_exists",
      "google",
      "An account with this email already exists. Sign in with your password, then link Google in account settings.",
    ],
    ["identity_in_use", "google", "That Google account is already linked to another user."],
    ["oidc_failed", undefined, "We couldn't sign you in. Please try again."],
    ["oidc_failed", "evil<b>", "We couldn't sign you in. Please try again."],
    ["rate_limited", "google", "Too many sign-in attempts. Wait a few minutes and try again."],
    ["something_else", "google", "Sign in didn't complete. Please try again."],
  ])("%s / %s", (code, provider, text) => {
    expect(signInErrorMessage(code, provider)).toBe(text);
  });
});

describe("linkErrorMessage", () => {
  it.each([
    ["identity_in_use", "google", "That Google account is already linked to another user."],
    ["oidc_cancelled", "google", "Linking Google was cancelled."],
    ["oidc_failed", "google", "We couldn't link Google. Please try again."],
    ["oidc_failed", undefined, "We couldn't link that account. Please try again."],
    ["session_expired", "google", "Your session timed out. Please try linking again."],
    ["rate_limited", "google", "Too many sign-in attempts. Wait a few minutes and try again."],
    ["weird", "google", "Linking didn't complete. Please try again."],
  ])("%s / %s", (code, provider, text) => {
    expect(linkErrorMessage(code, provider)).toBe(text);
  });
});
