import { screen } from "@testing-library/react";
import { renderRoute } from "@/test/render";

describe("not found (AC2)", () => {
  it("shows Page not found with a link home", async () => {
    renderRoute("/does-not-exist");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to home" })).toHaveAttribute("href", "/");
  });
});
