import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api, setOnSessionExpired } from "@/api/client";
import { errorResponse, stubApi } from "@/test/api";
import { jsonResponse, renderRoute, testMe } from "@/test/render";
import { installSessionExpiredHandler } from "./sessionExpired";

const unauthorized = () => errorResponse(401, "unauthenticated", "Sign in required");
const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

afterEach(() => {
  setOnSessionExpired(undefined);
});

describe("real session-expired handler (AC12)", () => {
  it("sends the user to sign-in with the current href, returns there after sign-in, and the call resolves with the 401", async () => {
    document.cookie = "csrf_token=tok; path=/";
    stubApi({
      "GET /api/health": health,
      "POST /api/v1/auth/email/verify/resend": unauthorized,
      "POST /api/v1/auth/refresh": unauthorized,
      "POST /api/v1/auth/sign-in": () => jsonResponse(testMe),
    });
    const user = userEvent.setup();
    // The only builder route today is "/", so the "page" is /?tab=1 (path, search and all).
    const { router, queryClient } = renderRoute("/?tab=1");
    installSessionExpiredHandler(router, queryClient);
    await screen.findByRole("heading", { name: "Dashboard" });

    const result = await api.POST("/api/v1/auth/email/verify/resend");
    expect(result.response.status).toBe(401);

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(router.state.location.search).toEqual({ redirect: "/?tab=1" });
    expect(queryClient.getQueryData(["auth", "me"])).toBeNull();

    await user.type(await screen.findByLabelText("Email"), "ada@example.com");
    await user.type(screen.getByLabelText("Password"), "correct-horse-1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.search).toEqual({ tab: 1 });
  });

  it("does not navigate when already on an auth page", async () => {
    document.cookie = "csrf_token=tok; path=/";
    stubApi({
      "POST /api/v1/auth/email/verify/resend": unauthorized,
      "POST /api/v1/auth/refresh": unauthorized,
    });
    const { router, queryClient } = renderRoute("/forgot-password", { me: null });
    installSessionExpiredHandler(router, queryClient);
    await screen.findByRole("heading", { name: "Reset your password" });
    await api.POST("/api/v1/auth/email/verify/resend");
    expect(router.state.location.pathname).toBe("/forgot-password");
  });
});
