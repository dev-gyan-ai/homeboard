import { api, readCsrfToken } from "@/api/client";
import { errorResponse, noContent, stubApi } from "@/test/api";

describe("client CSRF middleware (AC7 / AC12)", () => {
  it("fetches /csrf first when the cookie is missing, then sends X-CSRF-Token", async () => {
    const stub = stubApi({
      "GET /api/v1/auth/csrf": () => {
        document.cookie = "csrf_token=abc123; path=/";
        return noContent();
      },
      "POST /api/v1/auth/sign-out": noContent,
    });
    await api.POST("/api/v1/auth/sign-out");
    expect(stub.calls.map((c) => c.key)).toEqual([
      "GET /api/v1/auth/csrf",
      "POST /api/v1/auth/sign-out",
    ]);
    expect(stub.calls[1]?.request.headers.get("X-CSRF-Token")).toBe("abc123");
  });

  it("does not call /csrf when the cookie exists, and never for GET", async () => {
    document.cookie = "csrf_token=tok; path=/";
    const stub = stubApi({
      "POST /api/v1/auth/sign-out": noContent,
      "GET /api/v1/auth/me": () => noContent(),
    });
    await api.POST("/api/v1/auth/sign-out");
    await api.GET("/api/v1/auth/me");
    expect(stub.count("GET /api/v1/auth/csrf")).toBe(0);
    expect(stub.calls[0]?.request.headers.get("X-CSRF-Token")).toBe("tok");
    expect(stub.calls[1]?.request.headers.get("X-CSRF-Token")).toBeNull();
  });

  it("shares one /csrf request between concurrent unsafe calls", async () => {
    const stub = stubApi({
      "GET /api/v1/auth/csrf": () => {
        document.cookie = "csrf_token=shared; path=/";
        return noContent();
      },
      "POST /api/v1/auth/sign-out": noContent,
    });
    await Promise.all([api.POST("/api/v1/auth/sign-out"), api.POST("/api/v1/auth/sign-out")]);
    expect(stub.count("GET /api/v1/auth/csrf")).toBe(1);
  });

  describe("cookie names (S0-006 A5)", () => {
    // Secure deployments issue __Host-csrf_token (Secure is required for the prefix).
    const setHostCookie = (value: string) => {
      document.cookie = `__Host-csrf_token=${value}; path=/; secure`;
    };
    const useHttps = () => {
      vi.stubGlobal("location", { origin: globalThis.location.origin, protocol: "https:" });
    };
    beforeEach(useHttps);
    afterEach(() => {
      vi.unstubAllGlobals();
    });

    it("echoes __Host-csrf_token on Secure deployments, without calling /csrf", async () => {
      setHostCookie("hosttok");
      const stub = stubApi({ "POST /api/v1/auth/sign-out": noContent });
      await api.POST("/api/v1/auth/sign-out");
      expect(stub.count("GET /api/v1/auth/csrf")).toBe(0);
      expect(stub.calls[0]?.request.headers.get("X-CSRF-Token")).toBe("hosttok");
    });

    it("ignores a planted csrf_token on https and fetches /csrf instead", async () => {
      document.cookie = "csrf_token=planted; path=/";
      const stub = stubApi({
        "GET /api/v1/auth/csrf": () => {
          setHostCookie("issued");
          return noContent();
        },
        "POST /api/v1/auth/sign-out": noContent,
      });
      expect(readCsrfToken()).toBeUndefined();
      await api.POST("/api/v1/auth/sign-out");
      expect(stub.count("GET /api/v1/auth/csrf")).toBe(1);
      expect(stub.calls.at(-1)?.request.headers.get("X-CSRF-Token")).toBe("issued");
    });

    it("re-fetches /csrf on a csrf_failed retry rather than reusing a stray cookie", async () => {
      setHostCookie("old");
      let attempts = 0;
      const stub = stubApi({
        "GET /api/v1/auth/csrf": () => {
          setHostCookie("new");
          return noContent();
        },
        "POST /api/v1/auth/sign-out": () => {
          attempts += 1;
          if (attempts > 1) return noContent();
          document.cookie = "__Host-csrf_token=; max-age=0; path=/; secure";
          document.cookie = "csrf_token=stray; path=/";
          return errorResponse(403, "csrf_failed", "CSRF token missing or wrong");
        },
      });
      const result = await api.POST("/api/v1/auth/sign-out");
      expect(result.response.status).toBe(204);
      expect(stub.count("GET /api/v1/auth/csrf")).toBe(1);
      expect(stub.calls.at(-1)?.request.headers.get("X-CSRF-Token")).toBe("new");
    });

    it("prefers __Host-csrf_token when both cookies are present", async () => {
      document.cookie = "csrf_token=planted; path=/";
      setHostCookie("real");
      const stub = stubApi({ "POST /api/v1/auth/sign-out": noContent });
      await api.POST("/api/v1/auth/sign-out");
      expect(stub.calls[0]?.request.headers.get("X-CSRF-Token")).toBe("real");
    });

    it("reads only csrf_token on http, ignoring __Host-", () => {
      vi.unstubAllGlobals();
      setHostCookie("hosttok");
      expect(readCsrfToken()).toBeUndefined();
      document.cookie = "csrf_token=local; path=/";
      expect(readCsrfToken()).toBe("local");
    });

    it("falls back to csrf_token locally", () => {
      vi.unstubAllGlobals();
      document.cookie = "csrf_token=local; path=/";
      expect(readCsrfToken()).toBe("local");
    });

    it("fetches /csrf when neither cookie exists, then echoes the __Host- cookie it set", async () => {
      const stub = stubApi({
        "GET /api/v1/auth/csrf": () => {
          setHostCookie("issued");
          return noContent();
        },
        "POST /api/v1/auth/sign-out": noContent,
      });
      await api.POST("/api/v1/auth/sign-out");
      expect(stub.count("GET /api/v1/auth/csrf")).toBe(1);
      expect(stub.calls.at(-1)?.request.headers.get("X-CSRF-Token")).toBe("issued");
    });

    it("re-reads the rotated __Host- cookie on a csrf_failed retry", async () => {
      setHostCookie("old");
      let attempts = 0;
      const stub = stubApi({
        "POST /api/v1/auth/sign-out": () => {
          attempts += 1;
          if (attempts > 1) return noContent();
          setHostCookie("fresh");
          return errorResponse(403, "csrf_failed", "CSRF token missing or wrong");
        },
      });
      const result = await api.POST("/api/v1/auth/sign-out");
      expect(result.response.status).toBe(204);
      expect(stub.calls.map((c) => c.request.headers.get("X-CSRF-Token"))).toEqual([
        "old",
        "fresh",
      ]);
    });
  });

  describe("csrf_failed retry", () => {
    const csrfFailed = () => errorResponse(403, "csrf_failed", "CSRF token missing or wrong");

    it("re-reads the cookie and retries once with the fresh token", async () => {
      document.cookie = "csrf_token=old; path=/";
      let attempts = 0;
      const stub = stubApi({
        "POST /api/v1/auth/sign-out": () => {
          attempts += 1;
          if (attempts > 1) return noContent();
          document.cookie = "csrf_token=fresh; path=/"; // another tab rotated it meanwhile
          return csrfFailed();
        },
      });
      const result = await api.POST("/api/v1/auth/sign-out");
      expect(result.response.status).toBe(204);
      expect(stub.calls.map((c) => c.request.headers.get("X-CSRF-Token"))).toEqual([
        "old",
        "fresh",
      ]);
    });

    it("fetches /csrf when the cookie vanished, then retries", async () => {
      document.cookie = "csrf_token=old; path=/";
      let attempts = 0;
      const stub = stubApi({
        "GET /api/v1/auth/csrf": () => {
          document.cookie = "csrf_token=new; path=/";
          return noContent();
        },
        "POST /api/v1/auth/sign-out": () => {
          attempts += 1;
          if (attempts > 1) return noContent();
          document.cookie = "csrf_token=; max-age=0; path=/";
          return csrfFailed();
        },
      });
      const result = await api.POST("/api/v1/auth/sign-out");
      expect(result.response.status).toBe(204);
      expect(stub.count("GET /api/v1/auth/csrf")).toBe(1);
      expect(stub.calls.at(-1)?.request.headers.get("X-CSRF-Token")).toBe("new");
    });

    it("does not retry a second csrf_failed", async () => {
      document.cookie = "csrf_token=old; path=/";
      const stub = stubApi({ "POST /api/v1/auth/sign-out": csrfFailed });
      const result = await api.POST("/api/v1/auth/sign-out");
      expect(result.response.status).toBe(403);
      expect(stub.count("POST /api/v1/auth/sign-out")).toBe(2);
    });

    it("does not retry other 403s", async () => {
      document.cookie = "csrf_token=old; path=/";
      const stub = stubApi({
        "POST /api/v1/auth/sign-out": () => errorResponse(403, "permission_denied", "No"),
      });
      await api.POST("/api/v1/auth/sign-out");
      expect(stub.count("POST /api/v1/auth/sign-out")).toBe(1);
    });
  });
});
