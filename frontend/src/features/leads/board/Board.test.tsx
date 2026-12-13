import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { renderRoute } from "@/test/render";
import { LEAD_STATUS_LABELS } from "../options";
import { sam } from "../testData";
import { MOVE_ERROR_MESSAGE } from "./useMoveLead";
import { STATUS_PATH, card, desktop, phone, stubBoard } from "./testData";

async function openBoard(path = "/leads/board") {
  const result = renderRoute(path, signedInAs("owner"));
  await screen.findByRole("heading", { level: 1, name: "Leads" });
  return result;
}

const column = (name: string) => screen.getByRole("region", { name });

describe("Lead board (S1-004)", () => {
  beforeEach(desktop);

  it("AC1: six columns in order, each card shows title, contact, value, confidence, salesperson", async () => {
    stubBoard({
      new: [card(1, "new", { estimated_value: "25000.50", confidence: 60, salesperson: sam })],
      won: [card(2, "won")],
    });
    await openBoard();
    await screen.findByText("Lead 1");
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["New", "Contacted", "Estimating", "Proposal Sent", "Won", "Lost"]);
    const first = within(column("New")).getByRole("listitem");
    expect(within(first).getByRole("link", { name: "Lead 1" })).toBeInTheDocument();
    expect(within(first).getByText("Dana Homeowner")).toBeInTheDocument();
    expect(within(first).getByText("$25,000.50")).toBeInTheDocument();
    expect(within(first).getByText("60%")).toBeInTheDocument();
    expect(within(first).getByText("Sam Seller")).toBeInTheDocument();
    expect(within(column("Won")).getByText("Lead 2")).toBeInTheDocument();
  });

  it("AC2: the header shows the server's count and exact total, not a sum of the cards", async () => {
    stubBoard(
      {
        new: [
          card(1, "new", { estimated_value: "0.10" }),
          card(2, "new", { estimated_value: "0.20" }),
        ],
        contacted: [card(3, "contacted", { estimated_value: "1234567890123.45" })],
      },
      {
        // More leads than the two loaded cards; a client-side float sum would show $0.30.
        new: { count: 150, value: "12345.67" },
        contacted: { value: "1234567890123.45" },
      },
    );
    await openBoard();
    await screen.findByText("Lead 1");
    const header = within(column("New")).getByRole("banner");
    expect(within(header).getByText("150 leads")).toBeInTheDocument();
    expect(within(header).getByText("$12,345.67")).toBeInTheDocument();
    expect(within(header).queryByText("$0.30")).toBeNull();
    const contacted = within(column("Contacted")).getByRole("banner");
    expect(within(contacted).getByText("$1,234,567,890,123.45")).toBeInTheDocument();
    expect(within(column("Lost")).getByText("0 leads")).toBeInTheDocument();
    expect(within(column("Lost")).getByText("$0.00")).toBeInTheDocument();
  });

  it("AC4: cards keep the server's newest-first order; each column asks for it", async () => {
    const api = stubBoard({
      new: [
        card(1, "new", { created_at: "2026-12-03T10:00:00Z" }),
        card(2, "new", { created_at: "2026-12-02T10:00:00Z" }),
        card(3, "new", { created_at: "2026-12-01T10:00:00Z" }),
      ],
    });
    await openBoard();
    await screen.findByText("Lead 1");
    const titles = within(column("New"))
      .getAllByRole("listitem")
      .map((li) => within(li).getByRole("link").textContent);
    expect(titles).toEqual(["Lead 1", "Lead 2", "Lead 3"]);
    for (const params of api.listParams()) {
      expect(params.get("sort")).toBe("created_at");
      expect(params.get("order")).toBe("desc");
    }
  });

  it("AC7: Won and Lost ask for 20 cards and link to the filtered list", async () => {
    const won = Array.from({ length: 20 }, (_, i) => card(100 + i, "won"));
    const api = stubBoard({ won }, { won: { count: 25 } });
    await openBoard();
    await screen.findByText("Lead 100");
    const limits = new Map(api.listParams().map((p) => [p.get("status"), p.get("limit")]));
    expect(Object.fromEntries(limits)).toMatchObject({
      won: "20",
      lost: "20",
      new: "100",
      contacted: "100",
    });
    const link = within(column("Won")).getByRole("link", { name: /Show all/ });
    expect(decodeURIComponent(link.getAttribute("href") ?? "")).toContain(`status=["won"]`);
    expect(link.getAttribute("href")).toContain("view=list");
    expect(within(column("New")).queryByRole("link", { name: /Show all/ })).toBeNull();
  });

  it("AC11: an empty column says so; no leads at all shows the first-lead prompt", async () => {
    stubBoard({ new: [card(1, "new")] });
    await openBoard();
    await screen.findByText("Lead 1");
    expect(within(column("Contacted")).getByText("No leads here")).toBeInTheDocument();
  });

  it("AC11: with no leads the board shows 'Add your first lead'", async () => {
    stubBoard({});
    await openBoard();
    const add = await screen.findByRole("link", { name: "Add your first lead" });
    expect(add).toHaveAttribute("href", "/leads/new");
    expect(screen.queryByRole("region", { name: "New" })).toBeNull();
  });

  it("AC3: Move to changes the status on the server, only that lead's", async () => {
    const api = stubBoard({ new: [card(1, "new"), card(2, "new")] });
    await openBoard();
    await screen.findByText("Lead 1");
    await userEvent.click(screen.getByRole("button", { name: "Move Lead 1 to another stage" }));
    expect(screen.queryByRole("menuitem", { name: "Move to New" })).toBeNull();
    await userEvent.click(await screen.findByRole("menuitem", { name: "Move to Contacted" }));
    // Optimistic: the card is in Contacted at once and counts changed by one.
    await waitFor(() => {
      expect(within(column("Contacted")).getByText("Lead 1")).toBeInTheDocument();
    });
    expect(within(column("New")).queryByText("Lead 1")).toBeNull();
    expect(within(column("New")).getByText("Lead 2")).toBeInTheDocument();
    const posts = api.calls.filter((c) => c.request.method === "POST");
    expect(posts.map((c) => c.key)).toEqual([STATUS_PATH(card(1, "new").id)]);
    expect(api.bodies[0]).toEqual({
      status: "contacted",
      lost_reason: null,
    });
  });

  it("AC3: a rejected move puts the card back and shows an error", async () => {
    const errorToast = vi.spyOn(toast, "error").mockImplementation(() => "t");
    stubBoard(
      { new: [card(1, "new")] },
      {},
      {
        [STATUS_PATH(card(1, "new").id)]: () =>
          errorResponse(422, "validation_error", "Not allowed"),
      },
    );
    await openBoard();
    await screen.findByText("Lead 1");
    await userEvent.click(screen.getByRole("button", { name: "Move Lead 1 to another stage" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Move to Estimating" }));
    await waitFor(() => {
      expect(errorToast).toHaveBeenCalledWith(MOVE_ERROR_MESSAGE);
    });
    await waitFor(() => {
      expect(within(column("New")).getByText("Lead 1")).toBeInTheDocument();
    });
    expect(within(column("Estimating")).queryByText("Lead 1")).toBeNull();
  });

  it("AC3: dropping a card on another column moves it; the same column does nothing", async () => {
    const api = stubBoard({ new: [card(1, "new")] }, {});
    await openBoard();
    const item = (await screen.findByText("Lead 1")).closest("li") as HTMLElement;
    expect(item).toHaveAttribute("draggable", "true");
    const data = new Map<string, string>();
    const dataTransfer = {
      types: ["application/x-lead-id"],
      setData: (k: string, v: string) => data.set(k, v),
      getData: (k: string) => data.get(k) ?? "",
      effectAllowed: "",
      dropEffect: "",
    };
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.dragStart(item, { dataTransfer });
    fireEvent.drop(column("New"), { dataTransfer });
    expect(api.calls.some((c) => c.request.method === "POST")).toBe(false);
    fireEvent.dragOver(column("Estimating"), { dataTransfer });
    expect(column("Estimating")).toHaveAttribute("data-drop-over", "true");
    fireEvent.drop(column("Estimating"), { dataTransfer });
    await waitFor(() => {
      expect(within(column("Estimating")).getByText("Lead 1")).toBeInTheDocument();
    });
    expect(api.count(STATUS_PATH(card(1, "new").id))).toBe(1);
  });

  it("AC3: moving to Lost asks for a reason first; Cancel leaves the card", async () => {
    const api = stubBoard({ new: [card(1, "new")] }, {});
    await openBoard();
    await screen.findByText("Lead 1");
    await userEvent.click(screen.getByRole("button", { name: "Move Lead 1 to another stage" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Move to Lost" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(within(column("New")).getByText("Lead 1")).toBeInTheDocument();
    expect(api.calls.some((c) => c.request.method === "POST")).toBe(false);

    await userEvent.click(screen.getByRole("button", { name: "Move Lead 1 to another stage" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Move to Lost" }));
    const again = await screen.findByRole("dialog");
    await userEvent.type(within(again).getByRole("textbox"), "Too pricey");
    await userEvent.click(within(again).getByRole("button", { name: "Mark as lost" }));
    await waitFor(() => {
      expect(within(column("Lost")).getByText("Lead 1")).toBeInTheDocument();
    });

    expect(api.bodies[0]).toEqual({
      status: "lost",
      lost_reason: "Too pricey",
    });
  });

  it("AC3: a second Lost move starts with an empty reason and saves its own", async () => {
    const api = stubBoard({ new: [card(1, "new"), card(2, "new")] });
    await openBoard();
    await screen.findByText("Lead 2");
    await userEvent.click(screen.getByRole("button", { name: "Move Lead 1 to another stage" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Move to Lost" }));
    const first = await screen.findByRole("dialog");
    await userEvent.type(within(first).getByRole("textbox"), "Went with a competitor");
    await userEvent.click(within(first).getByRole("button", { name: "Mark as lost" }));
    await waitFor(() => {
      expect(within(column("Lost")).getByText("Lead 1")).toBeInTheDocument();
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    await userEvent.click(screen.getByRole("button", { name: "Move Lead 2 to another stage" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Move to Lost" }));
    const second = await screen.findByRole("dialog");
    expect(within(second).getByRole("textbox")).toHaveValue("");
    await userEvent.click(within(second).getByRole("button", { name: "Mark as lost" }));
    await waitFor(() => {
      expect(within(column("Lost")).getByText("Lead 2")).toBeInTheDocument();
    });
    expect(api.bodies).toEqual([
      { status: "lost", lost_reason: "Went with a competitor" },
      { status: "lost", lost_reason: null },
    ]);
  });

  it("A6: after Move to, keyboard focus returns to the moved card's Move button", async () => {
    stubBoard({ new: [card(1, "new")] });
    await openBoard();
    await screen.findByText("Lead 1");
    await userEvent.click(screen.getByRole("button", { name: "Move Lead 1 to another stage" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Move to Contacted" }));
    await waitFor(() => {
      expect(within(column("Contacted")).getByText("Lead 1")).toBeInTheDocument();
    });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Move Lead 1 to another stage" })).toHaveFocus();
    });
  });
});

describe("Lead board on a phone (S1-004 AC10)", () => {
  beforeEach(phone);

  it("shows a stage selector and one column at a time, with no drag and a 44 px Move to", async () => {
    stubBoard(
      { new: [card(1, "new")], contacted: [card(2, "contacted")] },
      { contacted: { count: 1, value: "5.00" } },
    );
    await openBoard();
    await screen.findByText("Lead 1");
    const selector = screen.getByRole("group", { name: "Stage" });
    const buttons = within(selector).getAllByRole("button");
    expect(buttons.map((b) => b.textContent)).toEqual([
      "New (1)",
      "Contacted (1)",
      "Estimating (0)",
      "Proposal Sent (0)",
      "Won (0)",
      "Lost (0)",
    ]);
    for (const b of buttons) expect(b).toHaveClass("min-h-11");
    expect(screen.getByRole("region", { name: "New" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Contacted" })).toBeNull();
    const item = screen.getByText("Lead 1").closest("li") as HTMLElement;
    expect(item).not.toHaveAttribute("draggable");
    expect(screen.getByRole("button", { name: "Move Lead 1 to another stage" })).toHaveClass(
      "size-11",
    );

    await userEvent.click(within(selector).getByRole("button", { name: "Contacted (1)" }));
    expect(within(selector).getByRole("button", { name: "Contacted (1)" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(await screen.findByText("Lead 2")).toBeInTheDocument();
    expect(screen.queryByText("Lead 1")).toBeNull();
    expect(LEAD_STATUS_LABELS.contacted).toBe("Contacted");
  });
});
