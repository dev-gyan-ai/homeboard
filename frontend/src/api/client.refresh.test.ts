import { api, setOnSessionExpired } from "@/api/client";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { jsonResponse } from "@/test/render";

const me = {
  user: { id: "1", email: "a@b.co", name: "A", email_verified: true, has_password: true },
};
const unauthorized = () => errorResponse(401, "unauthenticated", "Sign in required");

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});
afterEach(() => {
  setOnSessionExpired(undefined);
});

describe("client silent refresh (AC12)", () => {
  it("on 401 refreshes once and retries the request with the same body", async () => {
    let attempts = 0;
    const stub = stubApi({
      "POST /api/v1/auth/email/verify/resend": () => {
        attempts += 1;
        return attempts === 1 ? unauthorized() : jsonResponse({ status: "accepted" }, 202);
      },
      "POST /api/v1/auth/refresh": noContent,
    });
    const result = await api.POST("/api/v1/auth/email/verify/resend");
    expect(result.response.status).toBe(202);
    expect(stub.count("POST /api/v1/auth/refresh")).toBe(1);
    expect(stub.count("POST /api/v1/auth/email/verify/resend")).toBe(2);
  });

  it("resends the JSON body and the rotated CSRF token on the retry", async () => {
    const seen: { body: unknown; csrf: string | null }[] = [];
    const stub = stubApi({
      // Not in the generated schema yet, so it is cast: only the middleware is under test.
      "POST /api/v1/projects": async (request) => {
        seen.push({
          body: await request.clone().json(),
          csrf: request.headers.get("X-CSRF-Token"),
        });
        return seen.length === 1 ? unauthorized() : jsonResponse({ ok: true });
      },
      "POST /api/v1/auth/refresh": () => {
        document.cookie = "csrf_token=rotated; path=/";
        return noContent();
      },
    });
    const result = await api.POST(
      "/api/v1/projects" as never,
      { body: { name: "Kitchen" } } as never,
    );
    expect(result.response.status).toBe(200);
    expect(stub.count("POST /api/v1/auth/refresh")).toBe(1);
    expect(seen).toEqual([
      { body: { name: "Kitchen" }, csrf: "tok" },
      { body: { name: "Kitchen" }, csrf: "rotated" },
    ]);
  });

  it("retries a GET after refreshing and returns the retried response", async () => {
    let attempts = 0;
    const stub = stubApi({
      "GET /api/v1/auth/me": () => {
        attempts += 1;
        return attempts === 1 ? unauthorized() : jsonResponse(me);
      },
      "POST /api/v1/auth/refresh": noContent,
    });
    const result = await api.GET("/api/v1/auth/me");
    expect(result.data).toEqual(me);
    expect(stub.count("POST /api/v1/auth/refresh")).toBe(1);
  });

  it("makes one refresh call for two concurrent 401s", async () => {
    const seen = new Set<string>();
    const stub = stubApi({
      "GET /api/v1/auth/me": () => {
        // First answer per call is 401; the retry (after refresh) succeeds.
        const key = String(seen.size);
        seen.add(key);
        return seen.size <= 2 ? unauthorized() : jsonResponse(me);
      },
      "POST /api/v1/auth/refresh": async () => {
        await new Promise((resolve) => setTimeout(resolve, 20));
        return noContent();
      },
    });
    const [a, b] = await Promise.all([api.GET("/api/v1/auth/me"), api.GET("/api/v1/auth/me")]);
    expect(a.response.status).toBe(200);
    expect(b.response.status).toBe(200);
    expect(stub.count("POST /api/v1/auth/refresh")).toBe(1);
  });

  it("calls onSessionExpired when the refresh fails", async () => {
    const expired = vi.fn();
    setOnSessionExpired(expired);
    const stub = stubApi({
      "POST /api/v1/auth/email/verify/resend": unauthorized,
      "POST /api/v1/auth/refresh": unauthorized,
    });
    const result = await api.POST("/api/v1/auth/email/verify/resend");
    expect(result.response.status).toBe(401);
    expect(stub.count("POST /api/v1/auth/refresh")).toBe(1);
    expect(expired).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["POST", "/api/v1/auth/sign-in", { email: "a@b.co", password: "x" }],
    ["POST", "/api/v1/auth/password/forgot", { email: "a@b.co" }],
    ["POST", "/api/v1/auth/magic-link/consume", { token: "t" }],
    ["POST", "/api/v1/auth/dev-login", { user_id: "u" }],
  ] as const)("never refreshes after a 401 from %s %s", async (_method, path, body) => {
    const stub = stubApi({
      [`POST ${path}`]: unauthorized,
      "POST /api/v1/auth/refresh": noContent,
    });
    await api.POST(path, { body } as never);
    expect(stub.count("POST /api/v1/auth/refresh")).toBe(0);
  });

  it("does not call onSessionExpired for the /me probe, but does for other requests", async () => {
    const expired = vi.fn();
    setOnSessionExpired(expired);
    stubApi({
      "GET /api/v1/auth/me": unauthorized,
      "POST /api/v1/auth/email/verify/resend": unauthorized,
      "POST /api/v1/auth/refresh": unauthorized,
    });
    await api.GET("/api/v1/auth/me");
    expect(expired).not.toHaveBeenCalled();
    await api.POST("/api/v1/auth/email/verify/resend");
    expect(expired).toHaveBeenCalledTimes(1);
  });

  it("keeps the user signed in when the refresh hits a 5xx or a network error", async () => {
    const expired = vi.fn();
    setOnSessionExpired(expired);
    stubApi({
      "POST /api/v1/auth/email/verify/resend": unauthorized,
      "POST /api/v1/auth/refresh": () => errorResponse(503, "service_unavailable", "Down"),
    });
    const result = await api.POST("/api/v1/auth/email/verify/resend");
    expect(result.response.status).toBe(401);
    expect(expired).not.toHaveBeenCalled();

    stubApi({
      "POST /api/v1/auth/email/verify/resend": unauthorized,
      "POST /api/v1/auth/refresh": () => {
        throw new TypeError("Failed to fetch");
      },
    });
    const again = await api.POST("/api/v1/auth/email/verify/resend");
    expect(again.response.status).toBe(401);
    expect(expired).not.toHaveBeenCalled();
  });

  it("does not refresh after a 401 from password/reset (exact-path exclusion)", async () => {
    const stub = stubApi({
      "POST /api/v1/auth/password/reset": unauthorized,
      "POST /api/v1/auth/refresh": noContent,
    });
    await api.POST("/api/v1/auth/password/reset", { body: { token: "t", new_password: "x" } });
    expect(stub.count("POST /api/v1/auth/refresh")).toBe(0);
  });

  it("an exception thrown by the session handler never escapes the request", async () => {
    setOnSessionExpired(() => {
      throw new Error("boom");
    });
    stubApi({
      "POST /api/v1/auth/email/verify/resend": unauthorized,
      "POST /api/v1/auth/refresh": unauthorized,
    });
    const result = await api.POST("/api/v1/auth/email/verify/resend");
    expect(result.response.status).toBe(401);
  });

  describe("cross-tab refresh", () => {
    function failOnceThenOk() {
      let attempts = 0;
      return () => {
        attempts += 1;
        return attempts === 1 ? unauthorized() : jsonResponse(me);
      };
    }

    it("skips the refresh call when another tab refreshed under 5 s ago, and still retries", async () => {
      localStorage.setItem("bm.refreshedAt", String(Date.now() - 1000));
      const stub = stubApi({
        "GET /api/v1/auth/me": failOnceThenOk(),
        "POST /api/v1/auth/refresh": noContent,
      });
      const result = await api.GET("/api/v1/auth/me");
      expect(result.response.status).toBe(200);
      expect(stub.count("POST /api/v1/auth/refresh")).toBe(0);
      expect(stub.count("GET /api/v1/auth/me")).toBe(2);
    });

    it("refreshes when the stamp is older than 5 s, and records a new stamp", async () => {
      localStorage.setItem("bm.refreshedAt", String(Date.now() - 6000));
      const stub = stubApi({
        "GET /api/v1/auth/me": failOnceThenOk(),
        "POST /api/v1/auth/refresh": noContent,
      });
      await api.GET("/api/v1/auth/me");
      expect(stub.count("POST /api/v1/auth/refresh")).toBe(1);
      expect(Date.now() - Number(localStorage.getItem("bm.refreshedAt"))).toBeLessThan(5000);
    });

    it("runs the refresh inside the auth-refresh Web Lock when available", async () => {
      const request = vi.fn((_name: string, callback: () => Promise<unknown>) => callback());
      Object.defineProperty(navigator, "locks", { value: { request }, configurable: true });
      try {
        stubApi({
          "GET /api/v1/auth/me": failOnceThenOk(),
          "POST /api/v1/auth/refresh": noContent,
        });
        await api.GET("/api/v1/auth/me");
        expect(request).toHaveBeenCalledWith("auth-refresh", expect.any(Function));
      } finally {
        Reflect.deleteProperty(navigator, "locks");
      }
    });
  });
});
