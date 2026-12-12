import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { jsonResponse, renderRoute } from "@/test/render";

const ok = { status: "ok", version: "1.2.3", commit: null, database: true };
const degraded = { status: "degraded", version: "1.2.3", commit: null, database: false };

describe("SystemStatusCard (AC5)", () => {
  it("shows Connected and the API version on 200", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(ok)));
    renderRoute("/");
    // First render in this file loads the lazy route chunk; under full-suite load that can
    // exceed findBy's default 1 s, so allow longer. The assertion itself is unchanged.
    expect(await screen.findByText("Connected", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText("API v1.2.3")).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("calls /api/health through the generated client", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(ok));
    vi.stubGlobal("fetch", fetchMock);
    renderRoute("/");
    await screen.findByText("Connected");
    const request = fetchMock.mock.calls[0]?.[0] as Request;
    expect(new URL(request.url).pathname).toBe("/api/health");
  });

  it("shows an error with Retry on a network failure, and recovers on retry", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", fetchMock);
    renderRoute("/");
    expect(await screen.findByText("Can't reach the API")).toBeInTheDocument();

    fetchMock.mockResolvedValue(jsonResponse(ok));
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Connected")).toBeInTheDocument();
  });

  it("toasts when Retry fails again", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderRoute("/");
    await user.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Still can't reach the API")).toBeInTheDocument();
  });

  it("shows the database-unavailable message on 503", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(degraded, 503)));
    renderRoute("/");
    expect(
      await screen.findByText("API is up but the database is unavailable"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("shows the generic error for other statuses", async () => {
    const body = {
      error: { code: "internal_error", message: "boom", details: null, request_id: "r1" },
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(body, 500)));
    renderRoute("/");
    expect(await screen.findByText("Can't reach the API")).toBeInTheDocument();
  });
});
