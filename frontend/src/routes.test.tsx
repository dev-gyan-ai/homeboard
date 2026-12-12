import { screen } from "@testing-library/react";
import { vi } from "vitest";
import { jsonResponse, renderRoute } from "@/test/render";

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValue(
        jsonResponse({ status: "ok", version: "1", commit: null, database: true }),
      ),
  );
});

describe("route trees (AC2)", () => {
  it("renders the builder shell at /", async () => {
    renderRoute("/");
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main navigation" })).toBeInTheDocument();
    expect(await screen.findByText("System status")).toBeInTheDocument();
  });

  it("renders the client portal at /portal", async () => {
    renderRoute("/portal");
    expect(await screen.findByRole("heading", { name: "Client portal home" })).toBeInTheDocument();
    expect(document.querySelector('[data-area="portal"]')).not.toBeNull();
  });

  it("renders the sub portal at /sub", async () => {
    renderRoute("/sub");
    expect(
      await screen.findByRole("heading", { name: "Subcontractor portal home" }),
    ).toBeInTheDocument();
  });
});
