import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, stubApi } from "@/test/api";
import { jsonResponse, renderRoute, testMe } from "@/test/render";

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

const unverified = { ...testMe, user: { ...testMe.user, email_verified: false } };
const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

describe("EmailVerificationBanner (AC9)", () => {
  beforeEach(() => {
    document.cookie = "csrf_token=tok; path=/";
  });

  it("is hidden for a verified user", async () => {
    stubApi({ "GET /api/health": health });
    renderRoute("/");
    await screen.findByRole("heading", { name: "Dashboard" });
    expect(screen.queryByRole("button", { name: "Resend" })).not.toBeInTheDocument();
  });

  it("shows for an unverified user and Resend calls the API, then toasts", async () => {
    const stub = stubApi({
      "GET /api/health": health,
      "POST /api/v1/auth/email/verify/resend": () => jsonResponse({ status: "accepted" }, 202),
    });
    const user = userEvent.setup();
    renderRoute("/", { me: unverified });
    expect(await screen.findByText("Please verify your email.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Resend" }));
    await vi.waitFor(() => {
      expect(toast.success).toHaveBeenCalled();
    });
    expect(stub.count("POST /api/v1/auth/email/verify/resend")).toBe(1);
  });

  it("toasts the wait time on 429", async () => {
    stubApi({
      "GET /api/health": health,
      "POST /api/v1/auth/email/verify/resend": () =>
        errorResponse(429, "rate_limited", "Slow down", { headers: { "Retry-After": "600" } }),
    });
    const user = userEvent.setup();
    renderRoute("/", { me: unverified });
    await user.click(await screen.findByRole("button", { name: "Resend" }));
    await vi.waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith("Too many requests. Try again in 10 minutes.");
    });
  });
});
