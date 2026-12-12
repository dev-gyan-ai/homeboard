import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { jsonResponse, renderRoute, testMe } from "@/test/render";

const anonymous = () => errorResponse(401, "unauthenticated", "Sign in required");

describe("route guard (AC12)", () => {
  it("redirects an anonymous visit to /sign-in with the original URL, then returns after sign-in", async () => {
    document.cookie = "csrf_token=tok; path=/";
    stubApi({
      "GET /api/v1/auth/me": anonymous,
      "POST /api/v1/auth/refresh": anonymous,
      "POST /api/v1/auth/sign-in": () => jsonResponse(testMe),
      "GET /api/health": () =>
        jsonResponse({ status: "ok", version: "1", commit: null, database: true }),
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/?tab=1", { me: "fetch" });

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/sign-in");
    expect(router.state.location.search).toEqual({ redirect: "/?tab=1" });

    await user.type(screen.getByLabelText("Email"), "ada@example.com");
    await user.type(screen.getByLabelText("Password"), "correct-horse-1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
    expect(router.state.location.search).toEqual({ tab: 1 });
  });

  it("ignores an unsafe redirect and lands on /", async () => {
    document.cookie = "csrf_token=tok; path=/";
    stubApi({
      "POST /api/v1/auth/sign-in": () => jsonResponse(testMe),
      "GET /api/health": () =>
        jsonResponse({ status: "ok", version: "1", commit: null, database: true }),
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/sign-in?redirect=//evil.com", { me: null });
    await user.type(await screen.findByLabelText("Email"), "ada@example.com");
    await user.type(screen.getByLabelText("Password"), "correct-horse-1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("sends a signed-in visitor away from /sign-in to the redirect target", async () => {
    stubApi({
      "GET /api/health": () =>
        jsonResponse({ status: "ok", version: "1", commit: null, database: true }),
    });
    const { router } = renderRoute("/sign-in?redirect=%2F", { me: testMe });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("signs out from the shell, clears the cache and lands on /sign-in", async () => {
    document.cookie = "csrf_token=tok; path=/";
    const stub = stubApi({
      "POST /api/v1/auth/sign-out": noContent,
      "GET /api/health": () =>
        jsonResponse({ status: "ok", version: "1", commit: null, database: true }),
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/");
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/sign-in");
    });
    expect(stub.count("POST /api/v1/auth/sign-out")).toBe(1);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});
