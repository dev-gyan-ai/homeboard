import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { jsonResponse, renderRoute, testMe } from "@/test/render";

const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function fillSignIn(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("Email"), "ada@example.com");
  await user.type(screen.getByLabelText("Password"), "wrong-password");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("SignInForm (AC12)", () => {
  it("shows client validation errors linked with aria-describedby", async () => {
    const user = userEvent.setup();
    renderRoute("/sign-in", { me: null });
    await user.click(await screen.findByRole("button", { name: "Sign in" }));
    const email = screen.getByLabelText("Email");
    expect(await screen.findByText("Enter your email address.")).toBeInTheDocument();
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(email.getAttribute("aria-describedby")).toBe("email-error");
  });

  it("shows the loading state while the request is pending", async () => {
    let release: (r: Response) => void = () => undefined;
    stubApi({
      "POST /api/v1/auth/sign-in": () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    });
    const user = userEvent.setup();
    renderRoute("/sign-in", { me: null });
    await fillSignIn(user);
    expect(await screen.findByRole("button", { name: "Signing in…" })).toBeDisabled();
    release(errorResponse(401, "invalid_credentials", "x"));
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("shows the generic message on 401", async () => {
    stubApi({
      "POST /api/v1/auth/sign-in": () =>
        errorResponse(401, "invalid_credentials", "Email or password is incorrect."),
    });
    const user = userEvent.setup();
    renderRoute("/sign-in", { me: null });
    await fillSignIn(user);
    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is incorrect.");
  });

  it("shows the wait time on 429", async () => {
    stubApi({
      "POST /api/v1/auth/sign-in": () =>
        errorResponse(429, "rate_limited", "Too many", { headers: { "Retry-After": "840" } }),
    });
    const user = userEvent.setup();
    renderRoute("/sign-in", { me: null });
    await fillSignIn(user);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts. Try again in 14 minutes.",
    );
  });

  it("toggles password visibility with a 44px button", async () => {
    const user = userEvent.setup();
    renderRoute("/sign-in", { me: null });
    const input = await screen.findByLabelText("Password");
    const toggle = screen.getByRole("button", { name: "Show password" });
    expect(toggle).toHaveClass("size-11");
    expect(input).toHaveAttribute("type", "password");
    await user.click(toggle);
    expect(input).toHaveAttribute("type", "text");
    expect(screen.getByRole("button", { name: "Hide password" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("sets autocomplete and inputmode for one-handed mobile entry", async () => {
    renderRoute("/sign-in", { me: null });
    const email = await screen.findByLabelText("Email");
    expect(email).toHaveAttribute("autocomplete", "email");
    expect(email).toHaveAttribute("inputmode", "email");
    expect(screen.getByLabelText("Password")).toHaveAttribute("autocomplete", "current-password");
  });
});

describe("SignUpForm (AC1, AC2)", () => {
  async function fill(user: ReturnType<typeof userEvent.setup>, password = "correct-horse-1") {
    await user.type(await screen.findByLabelText("Name"), "Ada");
    await user.type(screen.getByLabelText("Email"), "ada@example.com");
    await user.type(screen.getByLabelText("Password"), password);
    await user.click(screen.getByRole("button", { name: "Create account" }));
  }

  it("rejects a short password and a blank one inline, without calling the API", async () => {
    const stub = stubApi({});
    const user = userEvent.setup();
    renderRoute("/sign-up", { me: null });
    await fill(user, "short");
    expect(await screen.findByText("Password must be at least 10 characters.")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Password"));
    await user.type(screen.getByLabelText("Password"), "           ");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Password can't be only spaces.")).toBeInTheDocument();
    expect(stub.count("POST /api/v1/auth/sign-up")).toBe(0);
  });

  it("maps a server 422 onto the password field", async () => {
    stubApi({
      "POST /api/v1/auth/sign-up": () =>
        errorResponse(422, "validation_error", "Invalid", {
          details: [
            {
              field: "body.password",
              message: "Password must be at least 10 characters.",
              code: "password_too_short",
            },
          ],
        }),
    });
    const user = userEvent.setup();
    renderRoute("/sign-up", { me: null });
    await fill(user);
    expect(await screen.findByText("Password must be at least 10 characters.")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });

  it("shows friendly text for a server 422 on the email field", async () => {
    stubApi({
      "POST /api/v1/auth/sign-up": () =>
        errorResponse(422, "validation_error", "Invalid", {
          details: [
            {
              field: "body.email",
              message:
                "value is not a valid email address: The part after the @-sign is a special-use or reserved name",
              code: "value_error",
            },
          ],
        }),
    });
    const user = userEvent.setup();
    renderRoute("/sign-up", { me: null });
    await fill(user);
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/special-use|reserved/);
  });

  it("signed_in: refetches /me and lands on Home", async () => {
    let signedIn = false;
    stubApi({
      "POST /api/v1/auth/sign-up": () => {
        signedIn = true;
        return jsonResponse({ status: "signed_in" });
      },
      "GET /api/v1/auth/me": () =>
        signedIn ? jsonResponse(testMe) : errorResponse(401, "unauthenticated", "x"),
      "GET /api/health": health,
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/sign-up", { me: null });
    await fill(user);
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("check_email: shows the neutral notice with no 'already registered' wording", async () => {
    stubApi({ "POST /api/v1/auth/sign-up": () => jsonResponse({ status: "check_email" }) });
    const user = userEvent.setup();
    renderRoute("/sign-up", { me: null });
    await fill(user);
    expect(await screen.findByText("Check your inbox to continue.")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/already|registered|exists/i);
  });
});

describe("ForgotPasswordForm", () => {
  it("always shows the neutral confirmation", async () => {
    stubApi({
      "POST /api/v1/auth/password/forgot": () => jsonResponse({ status: "accepted" }, 202),
    });
    const user = userEvent.setup();
    renderRoute("/forgot-password", { me: null });
    await user.type(await screen.findByLabelText("Email"), "nobody@example.com");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(
      await screen.findByText("If an account exists for that email, we've sent a reset link."),
    ).toBeInTheDocument();
  });

  it("shows the wait time on 429", async () => {
    stubApi({
      "POST /api/v1/auth/password/forgot": () =>
        errorResponse(429, "rate_limited", "x", { headers: { "Retry-After": "30" } }),
    });
    const user = userEvent.setup();
    renderRoute("/forgot-password", { me: null });
    await user.type(await screen.findByLabelText("Email"), "a@example.com");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Try again in 1 minute.");
  });
});

describe("ResetPasswordForm (AC8 UI)", () => {
  it("reads the token from the fragment, strips it from the URL and submits it", async () => {
    window.history.replaceState(null, "", "/reset-password#token=tok-123");
    const stub = stubApi({ "POST /api/v1/auth/password/reset": noContent });
    const user = userEvent.setup();
    renderRoute("/reset-password", { me: null });
    await user.type(await screen.findByLabelText("New password"), "brand-new-pass-1");
    expect(window.location.hash).toBe("");
    await user.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByText(/Your password was changed/)).toBeInTheDocument();
    const request = stub.calls.find((c) => c.key === "POST /api/v1/auth/password/reset")?.request;
    expect(await request?.json()).toEqual({ token: "tok-123", new_password: "brand-new-pass-1" });
  });

  it("clears the cached user after a successful reset (all sessions are revoked)", async () => {
    window.history.replaceState(null, "", "/reset-password#token=tok-123");
    stubApi({ "POST /api/v1/auth/password/reset": noContent });
    const user = userEvent.setup();
    const { queryClient } = renderRoute("/reset-password", { me: testMe });
    await user.type(await screen.findByLabelText("New password"), "brand-new-pass-1");
    await user.click(screen.getByRole("button", { name: "Set new password" }));
    await screen.findByText(/Your password was changed/);
    expect(queryClient.getQueryData(["auth", "me"])).toBeNull();
  });

  it.each([
    ["token_used", "This link was already used."],
    ["token_expired", "This link has expired."],
    ["token_invalid", "This link isn't valid."],
  ])("shows the %s state with a link to request a new one", async (code, text) => {
    window.history.replaceState(null, "", "/reset-password#token=t");
    stubApi({ "POST /api/v1/auth/password/reset": () => errorResponse(400, code, "x") });
    const user = userEvent.setup();
    renderRoute("/reset-password", { me: null });
    await user.type(await screen.findByLabelText("New password"), "brand-new-pass-1");
    await user.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Request a new link" })).toHaveAttribute(
      "href",
      "/forgot-password",
    );
  });

  it("shows the invalid state when there is no token", async () => {
    renderRoute("/reset-password", { me: null });
    expect(await screen.findByText("This link isn't valid.")).toBeInTheDocument();
  });
});

describe("VerifyEmailStatus (AC9 UI)", () => {
  it("submits the fragment token once, strips it, and shows success", async () => {
    window.history.replaceState(null, "", "/verify-email#token=vtok");
    const stub = stubApi({ "POST /api/v1/auth/email/verify": noContent });
    renderRoute("/verify-email", { me: null });
    expect(await screen.findByText("Thanks, your email address is verified.")).toBeInTheDocument();
    expect(stub.count("POST /api/v1/auth/email/verify")).toBe(1);
    expect(window.location.hash).toBe("");
    const request = stub.calls.find((c) => c.key === "POST /api/v1/auth/email/verify")?.request;
    expect(await request?.json()).toEqual({ token: "vtok" });
  });

  it("shows the expired state", async () => {
    window.history.replaceState(null, "", "/verify-email#token=vtok");
    stubApi({ "POST /api/v1/auth/email/verify": () => errorResponse(400, "token_expired", "x") });
    renderRoute("/verify-email", { me: null });
    expect(await screen.findByText("This link has expired.")).toBeInTheDocument();
  });

  it("works for a visitor who is already signed in", async () => {
    window.history.replaceState(null, "", "/verify-email#token=vtok");
    stubApi({ "POST /api/v1/auth/email/verify": noContent });
    renderRoute("/verify-email", { me: testMe });
    expect(await screen.findByText("Thanks, your email address is verified.")).toBeInTheDocument();
  });
});
