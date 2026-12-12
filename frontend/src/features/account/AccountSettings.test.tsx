import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi, type Handler } from "@/test/api";
import { jsonResponse, renderRoute, testMe } from "@/test/render";

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

const googleIdentity = {
  id: "0198f0a0-0000-7000-8000-0000000000c1",
  provider: "google",
  email: "ada@gmail.example",
  created_at: "2026-12-01T10:00:00Z",
};

const methods = (has_password: boolean, identities: unknown[]) => () =>
  jsonResponse({ has_password, identities });

const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

const config =
  (providers: string[] = ["google"]) =>
  () =>
    jsonResponse({ providers, dev_login: false });

function stub(routes: Record<string, Handler>) {
  return stubApi({
    "GET /api/v1/auth/config": config(),
    "GET /api/v1/auth/me": () => jsonResponse(testMe),
    ...routes,
  });
}

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
  vi.mocked(toast.success).mockClear();
});

function methodsList() {
  return screen.findByRole("list", { name: "Sign-in methods" });
}

describe("Account settings: sign-in methods (AC7)", () => {
  it("is linked from the navigation", async () => {
    stub({ "GET /api/v1/auth/sign-in-methods": methods(true, []), "GET /api/health": health });
    const user = userEvent.setup();
    const { router } = renderRoute("/");
    await user.click(
      within(await screen.findByRole("navigation", { name: "Main navigation" })).getByRole("link", {
        name: "Account settings",
      }),
    );
    expect(await screen.findByRole("heading", { name: "Account settings" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/settings/account");
  });

  it("shows a loading state, then the password and the linked Google account", async () => {
    let release: (r: Response) => void = () => undefined;
    stub({
      "GET /api/v1/auth/sign-in-methods": () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    });
    renderRoute("/settings/account");
    expect(await screen.findByText("Loading sign-in methods…")).toBeInTheDocument();
    release(jsonResponse({ has_password: true, identities: [googleIdentity] }));
    const list = await methodsList();
    expect(within(list).getByText("Password")).toBeInTheDocument();
    expect(within(list).getByText("Google")).toBeInTheDocument();
    expect(within(list).getByText("ada@gmail.example")).toBeInTheDocument();
    expect(within(list).getByText(/^Linked /)).toBeInTheDocument();
    // Already linked: no Link button.
    expect(screen.queryByRole("link", { name: "Link Google account" })).not.toBeInTheDocument();
  });

  it("shows an error state with a working retry", async () => {
    let fail = true;
    stub({
      "GET /api/v1/auth/sign-in-methods": () =>
        fail
          ? errorResponse(500, "internal_error", "x")
          : jsonResponse({ has_password: true, identities: [] }),
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    expect(await screen.findByText("We couldn't load your sign-in methods.")).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await methodsList()).toBeInTheDocument();
  });

  it("offers Link Google for an unlinked, configured provider", async () => {
    stub({ "GET /api/v1/auth/sign-in-methods": methods(true, []) });
    renderRoute("/settings/account");
    const link = await screen.findByRole("link", { name: "Link Google account" });
    const url = new URL(link.getAttribute("href") ?? "", "http://app.example");
    expect(url.pathname).toBe("/api/v1/auth/oidc/google/start");
    expect(url.searchParams.get("intent")).toBe("link");
    expect(url.searchParams.get("redirect")).toBe("/settings/account");
  });

  it("offers no Link button when Google isn't configured", async () => {
    const api = stub({
      "GET /api/v1/auth/config": config([]),
      "GET /api/v1/auth/sign-in-methods": methods(true, []),
    });
    renderRoute("/settings/account");
    await methodsList();
    await waitFor(() => {
      expect(api.count("GET /api/v1/auth/config")).toBe(1);
    });
    expect(screen.queryByRole("link", { name: /Link Google/ })).not.toBeInTheDocument();
  });

  it("disables Remove with a hint when only one method is left", async () => {
    stub({ "GET /api/v1/auth/sign-in-methods": methods(false, [googleIdentity]) });
    renderRoute("/settings/account");
    await methodsList();
    const remove = screen.getByRole("button", { name: "Remove Google" });
    expect(remove).toBeDisabled();
    expect(remove).toHaveAccessibleDescription(
      "This is your only way to sign in, so it can't be removed. Set a password or link another account first.",
    );
  });

  it("unlinks Google after confirming, then refreshes the list", async () => {
    let linked = true;
    const api = stub({
      "GET /api/v1/auth/sign-in-methods": () =>
        jsonResponse({ has_password: true, identities: linked ? [googleIdentity] : [] }),
      [`DELETE /api/v1/auth/identities/${googleIdentity.id}`]: () => {
        linked = false;
        return noContent();
      },
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await methodsList();
    await user.click(screen.getByRole("button", { name: "Remove Google" }));
    // The confirm step focuses the safe choice and sends nothing yet.
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    expect(api.count(`DELETE /api/v1/auth/identities/${googleIdentity.id}`)).toBe(0);
    await user.click(screen.getByRole("button", { name: "Yes, remove" }));
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith("Google was removed from your sign-in methods.");
    });
    await waitFor(() => {
      expect(screen.queryByText("ada@gmail.example")).not.toBeInTheDocument();
    });
    expect(api.count(`DELETE /api/v1/auth/identities/${googleIdentity.id}`)).toBe(1);
    expect(await screen.findByRole("link", { name: "Link Google account" })).toBeInTheDocument();
  });

  it("Cancel keeps the method and returns focus to Remove", async () => {
    const api = stub({ "GET /api/v1/auth/sign-in-methods": methods(true, [googleIdentity]) });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await methodsList();
    await user.click(screen.getByRole("button", { name: "Remove Google" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Remove Google" })).toHaveFocus();
    });
    expect(api.calls.some((c) => c.request.method === "DELETE")).toBe(false);
  });

  it("shows a friendly error and no success when the server refuses the last method", async () => {
    stub({
      "GET /api/v1/auth/sign-in-methods": methods(true, [googleIdentity]),
      [`DELETE /api/v1/auth/identities/${googleIdentity.id}`]: () =>
        errorResponse(422, "last_sign_in_method", "raw server text"),
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await methodsList();
    await user.click(screen.getByRole("button", { name: "Remove Google" }));
    await user.click(screen.getByRole("button", { name: "Yes, remove" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "You can't remove your only way to sign in. Set a password or link another account first.",
    );
    expect(document.body.textContent).not.toContain("raw server text");
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("treats an empty-body failure as an error, never a success", async () => {
    stub({
      "GET /api/v1/auth/sign-in-methods": methods(true, [googleIdentity]),
      [`DELETE /api/v1/auth/identities/${googleIdentity.id}`]: () =>
        new Response(null, { status: 500 }),
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await methodsList();
    await user.click(screen.getByRole("button", { name: "Remove Google" }));
    await user.click(screen.getByRole("button", { name: "Yes, remove" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong. Please try again.",
    );
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("removes the password when Google is also linked", async () => {
    let hasPassword = true;
    const api = stub({
      "GET /api/v1/auth/sign-in-methods": () =>
        jsonResponse({ has_password: hasPassword, identities: [googleIdentity] }),
      "DELETE /api/v1/auth/password": () => {
        hasPassword = false;
        return noContent();
      },
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await methodsList();
    await user.click(screen.getByRole("button", { name: "Remove Password" }));
    await user.click(screen.getByRole("button", { name: "Yes, remove" }));
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith(
        "Your password was removed. Your other devices were signed out.",
      );
    });
    expect(api.count("DELETE /api/v1/auth/password")).toBe(1);
    // The form switches to "Set a password" once the list is refreshed.
    expect(await screen.findByRole("heading", { name: "Set a password" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
  });
});

describe("Account settings: password (AC7)", () => {
  it("sets a password for a Google-only account without asking for a current one", async () => {
    const api = stub({
      "GET /api/v1/auth/sign-in-methods": methods(false, [googleIdentity]),
      "PUT /api/v1/auth/password": noContent,
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    expect(await screen.findByRole("heading", { name: "Set a password" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("New password"), "brand-new-pass-1");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith(
        "Password set. You can now sign in with your email and password.",
      );
    });
    const request = api.calls.find((c) => c.key === "PUT /api/v1/auth/password")?.request;
    expect(await request?.json()).toEqual({ new_password: "brand-new-pass-1" });
  });

  it("changes the password with the current one", async () => {
    const api = stub({
      "GET /api/v1/auth/sign-in-methods": methods(true, []),
      "PUT /api/v1/auth/password": noContent,
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await user.type(await screen.findByLabelText("Current password"), "old-password-1");
    await user.type(screen.getByLabelText("New password"), "brand-new-pass-1");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith(
        "Password changed. Your other devices were signed out.",
      );
    });
    const request = api.calls.find((c) => c.key === "PUT /api/v1/auth/password")?.request;
    expect(await request?.json()).toEqual({
      current_password: "old-password-1",
      new_password: "brand-new-pass-1",
    });
    expect(screen.getByLabelText("Current password")).toHaveValue("");
  });

  it("validates inline with the backend's messages, without calling the API", async () => {
    const api = stub({ "GET /api/v1/auth/sign-in-methods": methods(true, []) });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await user.type(await screen.findByLabelText("New password"), "short");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByText("Enter your current password.")).toBeInTheDocument();
    expect(screen.getByText("Password must be at least 10 characters.")).toBeInTheDocument();
    expect(api.count("PUT /api/v1/auth/password")).toBe(0);
  });

  it("maps current_password_incorrect onto the current password field", async () => {
    stub({
      "GET /api/v1/auth/sign-in-methods": methods(true, []),
      "PUT /api/v1/auth/password": () =>
        errorResponse(422, "current_password_incorrect", "raw server text"),
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await user.type(await screen.findByLabelText("Current password"), "wrong-password");
    await user.type(screen.getByLabelText("New password"), "brand-new-pass-1");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByText("Current password is incorrect.")).toBeInTheDocument();
    expect(screen.getByLabelText("Current password")).toHaveAttribute("aria-invalid", "true");
    expect(document.body.textContent).not.toContain("raw server text");
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("maps a server password rule onto the new password field", async () => {
    stub({
      "GET /api/v1/auth/sign-in-methods": methods(false, [googleIdentity]),
      "PUT /api/v1/auth/password": () =>
        errorResponse(422, "validation_error", "Invalid", {
          details: [
            {
              field: "body.new_password",
              message: "Password must be at most 128 characters.",
              code: "password_too_long",
            },
          ],
        }),
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await user.type(await screen.findByLabelText("New password"), "brand-new-pass-1");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect(await screen.findByText("Password must be at most 128 characters.")).toBeInTheDocument();
    expect(screen.getByLabelText("New password")).toHaveAttribute("aria-invalid", "true");
  });

  it("shows the wait time on 429", async () => {
    stub({
      "GET /api/v1/auth/sign-in-methods": methods(true, []),
      "PUT /api/v1/auth/password": () =>
        errorResponse(429, "rate_limited", "x", { headers: { "Retry-After": "900" } }),
    });
    const user = userEvent.setup();
    renderRoute("/settings/account");
    await user.type(await screen.findByLabelText("Current password"), "wrong-password");
    await user.type(screen.getByLabelText("New password"), "brand-new-pass-1");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts. Try again in 15 minutes.",
    );
    expect(toast.success).not.toHaveBeenCalled();
  });
});

describe("Account settings: returning from Google (AC7)", () => {
  it("toasts ?linked=google once and cleans the URL", async () => {
    stub({ "GET /api/v1/auth/sign-in-methods": methods(true, [googleIdentity]) });
    const { router } = renderRoute("/settings/account?linked=google");
    await methodsList();
    await waitFor(() => {
      expect(router.state.location.search).toEqual({});
    });
    expect(toast.success).toHaveBeenCalledWith(
      "Google is now linked to your account.",
      expect.objectContaining({ id: "account-linked" }),
    );
  });

  it.each([
    ["identity_in_use", "That Google account is already linked to another user."],
    ["oidc_cancelled", "Linking Google was cancelled."],
    ["oidc_failed", "We couldn't link Google. Please try again."],
    ["rate_limited", "Too many sign-in attempts. Wait a few minutes and try again."],
  ])("shows ?error=%s as a friendly message", async (code, text) => {
    stub({ "GET /api/v1/auth/sign-in-methods": methods(true, []) });
    const { router } = renderRoute(`/settings/account?error=${code}&provider=google`);
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    await waitFor(() => {
      expect(router.state.location.search).toEqual({});
    });
    // Still shown after the URL is cleaned.
    expect(screen.getByRole("alert")).toHaveTextContent(text);
    expect(toast.success).not.toHaveBeenCalled();
  });
});
