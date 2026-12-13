import { screen } from "@testing-library/react";
import { signedInAs } from "@/test/orgs";
import { renderRoute } from "@/test/render";
import { card, desktop, stubBoard } from "./testData";

describe("Board card New marker (S1-004 AC5)", () => {
  beforeEach(desktop);

  it("shows New only on an unseen lead in the New column", async () => {
    stubBoard({
      new: [
        card(1, "new", { is_unseen: true, source: "website_form" }),
        card(2, "new", { is_unseen: false }),
      ],
      contacted: [card(3, "contacted", { is_unseen: true })],
    });
    renderRoute("/leads/board", signedInAs("owner"));
    const unseen = (await screen.findByText("Lead 1")).closest("li") as HTMLElement;
    const seen = screen.getByText("Lead 2").closest("li") as HTMLElement;
    const moved = screen.getByText("Lead 3").closest("li") as HTMLElement;
    expect(unseen.textContent).toContain("New");
    expect(unseen.querySelector("[data-slot=badge]")?.textContent).toBe("New");
    expect(seen.querySelector("[data-slot=badge]")).toBeNull();
    expect(moved.querySelector("[data-slot=badge]")).toBeNull();
  });
});
