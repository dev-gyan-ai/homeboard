import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { AppErrorBoundary } from "@/components/AppErrorBoundary";
import { consoleIssues } from "@/test/console";

const { captureException, init } = vi.hoisted(() => ({
  captureException: vi.fn(),
  init: vi.fn(),
}));
vi.mock("@sentry/react", () => ({ init, captureException }));

function Boom(): never {
  throw new Error("kaboom");
}

describe("AppErrorBoundary (AC10)", () => {
  beforeEach(() => {
    vi.resetModules();
    captureException.mockClear();
    init.mockClear();
  });

  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("shows a friendly message instead of a blank page", () => {
    render(
      <AppErrorBoundary>
        <Boom />
      </AppErrorBoundary>,
    );
    expect(screen.getByText("Something went wrong")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
    consoleIssues.length = 0; // React logs the caught render error on purpose
  });

  it("does not report to Sentry without a DSN", async () => {
    vi.stubEnv("VITE_SENTRY_DSN", "");
    const { initSentry, reportError } = await import("@/lib/sentry");
    initSentry();
    reportError(new Error("x"));
    expect(init).not.toHaveBeenCalled();
    expect(captureException).not.toHaveBeenCalled();
  });

  it("reports to Sentry when a DSN is configured", async () => {
    vi.stubEnv("VITE_SENTRY_DSN", "https://key@example.invalid/1");
    const { initSentry, reportError } = await import("@/lib/sentry");
    initSentry();
    const err = new Error("x");
    reportError(err);
    expect(init).toHaveBeenCalledOnce();
    expect(captureException).toHaveBeenCalledWith(err, undefined);
  });
});
