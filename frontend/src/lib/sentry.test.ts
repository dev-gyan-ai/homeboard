import type * as Sentry from "@sentry/react";
import { vi } from "vitest";

const { init } = vi.hoisted(() => ({ init: vi.fn() }));
vi.mock("@sentry/react", () => ({ init, captureException: vi.fn() }));

import { initSentry, scrubBreadcrumb, scrubEvent, scrubTokens, scrubUrl } from "./sentry";

describe("Sentry scrubbing (A3)", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("strips query and fragment from URLs", () => {
    expect(scrubUrl("https://x.test/auth/verify?token=abc#frag")).toBe(
      "https://x.test/auth/verify",
    );
    expect(scrubUrl("/plain")).toBe("/plain");
  });

  it("scrubs event request urls and query strings", () => {
    const event = {
      request: { url: "https://x.test/a?token=1", query_string: "token=1" },
    } as Sentry.ErrorEvent;
    const out = scrubEvent(event);
    expect(out.request?.url).toBe("https://x.test/a");
    expect(out.request?.query_string).toBeUndefined();
  });

  it("scrubs breadcrumb urls", () => {
    const out = scrubBreadcrumb({ data: { url: "/a?token=1", from: "/b#x", to: "/c?y=1" } });
    expect(out.data).toEqual({ url: "/a", from: "/b", to: "/c" });
  });

  it("scrubs emailed token fragments from messages, transactions and breadcrumbs", () => {
    expect(scrubTokens("GET https://x.test/reset-password#token=abc_DEF-123 failed")).toBe(
      "GET https://x.test/reset-password#token=[redacted] failed",
    );
    const event = {
      transaction: "https://x.test/verify-email#token=secret",
      message: "navigated to /reset-password#token=secret",
      exception: { values: [{ value: "bad /verify-email#token=secret" }] },
      request: {
        url: "https://x.test/a#token=secret",
        headers: { Referer: "https://x.test/#token=s" },
      },
      breadcrumbs: [{ message: "to /x#token=secret", data: { to: "/x#token=secret" } }],
    } as unknown as Sentry.ErrorEvent;
    const json = JSON.stringify(scrubEvent(event));
    expect(json).not.toContain("secret");
    expect(json).not.toContain("Referer");
  });

  it("initialises with explicit privacy options and an environment", () => {
    vi.stubEnv("VITE_SENTRY_DSN", "https://key@example.invalid/1");
    initSentry();
    expect(init).toHaveBeenCalledWith(
      expect.objectContaining({
        dataCollection: expect.objectContaining({ userInfo: false, cookies: false }) as object,
        environment: expect.any(String) as string,
        beforeSend: scrubEvent,
        beforeBreadcrumb: scrubBreadcrumb,
      }),
    );
  });
});
