import { screen, waitFor } from "@testing-library/react";
import { errorResponse, stubApi } from "@/test/api";
import { jsonResponse, renderRoute } from "@/test/render";

const config = (providers: string[]) => () => jsonResponse({ providers, dev_login: false });

function startUrl(link: HTMLElement) {
  return new URL(link.getAttribute("href") ?? "", "http://app.example");
}

describe("SocialButtons (AC1, AC11)", () => {
  it.each([
    ["/sign-in", "Sign in"],
    ["/sign-up", "Create account"],
  ])("shows Continue with Google on %s when Google is configured", async (path, submit) => {
    stubApi({ "GET /api/v1/auth/config": config(["google"]) });
    renderRoute(path, { me: null });
    // The page (a lazy route chunk) renders first, then the button once the config arrives.
    await screen.findByRole("button", { name: submit });
    const link = await screen.findByRole("link", { name: "Continue with Google" });
    const url = startUrl(link);
    expect(url.pathname).toBe("/api/v1/auth/oidc/google/start");
    expect(url.searchParams.get("intent")).toBe("sign_in");
    expect(url.searchParams.get("redirect")).toBe("/");
  });

  it("carries the page's redirect into the start URL", async () => {
    stubApi({ "GET /api/v1/auth/config": config(["google"]) });
    renderRoute("/sign-in?redirect=%2Fprojects%2F42", { me: null });
    const link = await screen.findByRole("link", { name: "Continue with Google" });
    expect(startUrl(link).searchParams.get("redirect")).toBe("/projects/42");
  });

  it("is full width, 44px tall, and has the Google mark hidden from screen readers", async () => {
    stubApi({ "GET /api/v1/auth/config": config(["google"]) });
    renderRoute("/sign-in", { me: null });
    const link = await screen.findByRole("link", { name: "Continue with Google" });
    expect(link).toHaveClass("h-11", "w-full", "bg-white");
    const mark = link.querySelector("svg");
    expect(mark).toHaveAttribute("aria-hidden", "true");
    expect(mark?.querySelectorAll("path")).toHaveLength(4);
  });

  it("renders no button when no provider is configured (previews)", async () => {
    const stub = stubApi({ "GET /api/v1/auth/config": config([]) });
    renderRoute("/sign-in", { me: null });
    await screen.findByRole("button", { name: "Sign in" });
    await waitFor(() => {
      expect(stub.count("GET /api/v1/auth/config")).toBe(1);
    });
    expect(screen.queryByRole("link", { name: /Google/ })).not.toBeInTheDocument();
    expect(screen.queryByText("or use your email")).not.toBeInTheDocument();
  });

  it("renders no Apple button while Apple is deferred", async () => {
    stubApi({ "GET /api/v1/auth/config": config(["google", "apple"]) });
    renderRoute("/sign-in", { me: null });
    await screen.findByRole("link", { name: "Continue with Google" });
    expect(screen.queryByRole("link", { name: /Apple/ })).not.toBeInTheDocument();
  });

  it("keeps the password form usable when the config can't be loaded", async () => {
    const stub = stubApi({
      "GET /api/v1/auth/config": () => errorResponse(500, "internal_error", "x"),
    });
    renderRoute("/sign-in", { me: null });
    await waitFor(() => {
      expect(stub.count("GET /api/v1/auth/config")).toBe(1);
    });
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    expect(screen.queryByRole("link", { name: /Google/ })).not.toBeInTheDocument();
  });
});

describe("SignInPage provider errors (AC9)", () => {
  it.each([
    ["oidc_cancelled", "Sign-in was cancelled."],
    ["oidc_failed", "We couldn't sign you in with Google. Please try again."],
    [
      "oidc_account_exists",
      "An account with this email already exists. Sign in with your password, then link Google in account settings.",
    ],
  ])("shows the friendly message for %s", async (code, text) => {
    stubApi({ "GET /api/v1/auth/config": config(["google"]) });
    renderRoute(`/sign-in?error=${code}&provider=google`, { me: null });
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
  });

  it("shows a neutral message for an unknown code and never reflects the URL text", async () => {
    stubApi({ "GET /api/v1/auth/config": config(["google"]) });
    renderRoute("/sign-in?error=%3Cb%3Ehacked%3C%2Fb%3E&provider=%3Ci%3Ex", { me: null });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Sign in didn't complete. Please try again.",
    );
    expect(document.body.textContent).not.toMatch(/hacked|<i>/);
  });

  it("shows no notice without an error", async () => {
    stubApi({ "GET /api/v1/auth/config": config(["google"]) });
    renderRoute("/sign-in", { me: null });
    await screen.findByRole("link", { name: "Continue with Google" });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
