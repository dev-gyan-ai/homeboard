import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, makeEstimate } from "../header/testData";
import { makeSheet } from "../sheet/testData";
import type { EstimateVersion } from "./queries";

const base = `/api/v1/estimates/${ESTIMATE_ID}`;

function v(n: number, delta: string | null, total: string): EstimateVersion {
  return {
    id: `0198f0a0-0000-7000-8000-00000000${String(n).padStart(4, "0")}`,
    version: n,
    status: n === 3 ? "draft" : "superseded",
    is_latest: n === 3,
    grand_total: total,
    delta_from_previous: delta,
    created_at: "2026-12-12T15:00:00Z",
    created_by: { id: "u-1", display_name: "Ada Builder" },
    sent_at: null,
    accepted_at: null,
  };
}

function open(versions: EstimateVersion[], fail = false) {
  const estimate = makeEstimate();
  stubApi({
    [`GET ${base}`]: () => jsonResponse(estimate),
    [`GET ${base}/sheet`]: () => jsonResponse({ ...makeSheet(), estimate }),
    [`GET ${base}/versions`]: () =>
      fail ? new Response("boom", { status: 500 }) : jsonResponse(versions),
  });
  renderRoute(`/estimates/${ESTIMATE_ID}`, signedInAs("owner"));
}

describe("version history (S2-009 AC5, AC6, AC11, AC12)", () => {
  it("lists cards newest first with totals and signed deltas", async () => {
    open([v(1, null, "10000.00"), v(2, "4250.00", "14250.00"), v(3, "-120.00", "14130.00")]);
    await userEvent.click(await screen.findByRole("button", { name: "History" }));
    const dialog = await screen.findByRole("dialog", { name: "Version history" });
    const cards = within(dialog).getAllByRole("link");
    expect(cards.map((c) => c.getAttribute("aria-label"))).toEqual([
      "Open version 3",
      "Open version 2",
      "Open version 1",
    ]);
    expect(cards[0]).toHaveTextContent("$14,130.00");
    expect(within(dialog).getByTestId("delta-2")).toHaveTextContent("+$4,250.00");
    expect(within(dialog).getByTestId("delta-3")).toHaveTextContent("-$120.00");
    expect(within(dialog).queryByTestId("delta-1")).not.toBeInTheDocument();
    expect(cards[2]).toHaveTextContent("Ada Builder");
    expect(cards[2]).toHaveTextContent("Superseded");
    expect(cards[2]).toHaveAttribute("href", `/estimates/${v(1, null, "0").id}`);
    expect(cards[2]).toHaveClass("min-h-11");
  });

  it("copes with 50 versions", async () => {
    open(Array.from({ length: 50 }, (_, i) => v(i + 1, i === 0 ? null : "1.00", "5.00")));
    await userEvent.click(await screen.findByRole("button", { name: "History" }));
    const dialog = await screen.findByRole("dialog", { name: "Version history" });
    expect(within(dialog).getAllByRole("link")).toHaveLength(50);
  });

  it("shows an error with Try again when the history can't load", async () => {
    open([], true);
    await userEvent.click(await screen.findByRole("button", { name: "History" }));
    expect(await screen.findByText("We couldn't load the version history.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
