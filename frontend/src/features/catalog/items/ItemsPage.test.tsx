import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { setViewport } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import { COST_CODES, TREE } from "../cost-codes/testData";
import { ITEMS, labor, makeItem, mix, page } from "./testData";

async function openPage(role: BuilderRole = "owner", path = "/catalog/items") {
  const result = renderRoute(path, signedInAs(role));
  await screen.findByRole("heading", { level: 1, name: "Items" });
  return result;
}

const base = { [COST_CODES]: () => jsonResponse(TREE) };

describe("Items page (S2-004 AC3, AC11, AC12)", () => {
  it("shows the empty state with Add item for catalog.manage", async () => {
    stubApi({ ...base, [ITEMS]: () => jsonResponse(page([])) });
    await openPage();
    expect(await screen.findByText("No catalog items yet")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Add item" }).length).toBeGreaterThan(0);
  });

  it("hides write actions for a project manager", async () => {
    stubApi({ ...base, [ITEMS]: () => jsonResponse(page([mix])) });
    await openPage("project_manager");
    expect(await screen.findByText("Concrete mix")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add item" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Actions for/ })).not.toBeInTheDocument();
  });

  it("shows a table with formatted money and percent on desktop", async () => {
    setViewport("desktop");
    stubApi({ ...base, [ITEMS]: () => jsonResponse(page([mix, labor])) });
    await openPage();
    const table = await screen.findByRole("table");
    expect(within(table).getByText("$1,000.50")).toBeInTheDocument();
    expect(within(table).getByText("12.50%")).toBeInTheDocument();
    expect(within(table).getByText("Estimate default")).toBeInTheDocument();
    expect(within(table).getByText("Labor")).toBeInTheDocument();
  });

  it("shows cards below md and collapses the filters behind a button", async () => {
    setViewport("phone");
    stubApi({ ...base, [ITEMS]: () => jsonResponse(page([mix])) });
    await openPage();
    expect(await screen.findByRole("list", { name: "Catalog items" })).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Cost type")).not.toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: "Filters" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("Cost type")).toBeInTheDocument();
  });

  it("filters by cost type through the API and shows No items match with Clear filters", async () => {
    setViewport("desktop");
    const api = stubApi({
      ...base,
      [ITEMS]: (request) =>
        jsonResponse(
          new URL(request.url).searchParams.get("cost_type") === "equipment"
            ? page([])
            : page([mix]),
        ),
    });
    await openPage();
    await screen.findByText("Concrete mix");
    await userEvent.selectOptions(screen.getByLabelText("Cost type"), "equipment");
    expect(await screen.findByText("No items match")).toBeInTheDocument();
    const last = api.calls.filter((c) => c.key === ITEMS).at(-1);
    expect(new URL(last?.request.url ?? "").searchParams.get("cost_type")).toBe("equipment");
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(await screen.findByText("Concrete mix")).toBeInTheDocument();
  });

  it("sends the search text after a pause", async () => {
    setViewport("desktop");
    const api = stubApi({ ...base, [ITEMS]: () => jsonResponse(page([mix])) });
    await openPage();
    await screen.findByText("Concrete mix");
    await userEvent.type(screen.getByRole("searchbox", { name: "Search items" }), "mix");
    await waitFor(() => {
      const last = api.calls.filter((c) => c.key === ITEMS).at(-1);
      expect(new URL(last?.request.url ?? "").searchParams.get("q")).toBe("mix");
    });
  });

  it("asks for archived items with the toggle and restores one", async () => {
    setViewport("desktop");
    const archived = makeItem({ id: "i-9", name: "Old item", archived: true });
    const key = "POST /api/v1/catalog/items/i-9/restore";
    const api = stubApi({
      ...base,
      [ITEMS]: (request) =>
        jsonResponse(
          page(
            new URL(request.url).searchParams.get("include_archived") === "true"
              ? [mix, archived]
              : [mix],
          ),
        ),
      [key]: () => jsonResponse({ ...archived, archived: false }),
    });
    await openPage();
    await screen.findByText("Concrete mix");
    await userEvent.click(screen.getByRole("switch", { name: "Include archived" }));
    expect(await screen.findByText("Archived")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Actions for Old item" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Restore" }));
    await waitFor(() => {
      expect(api.count(key)).toBe(1);
    });
  });

  it("archives after confirming", async () => {
    setViewport("desktop");
    const key = "DELETE /api/v1/catalog/items/i-1";
    const api = stubApi({
      ...base,
      [ITEMS]: () => jsonResponse(page([mix])),
      [key]: () => noContent(),
    });
    await openPage();
    await screen.findByText("Concrete mix");
    await userEvent.click(screen.getByRole("button", { name: "Actions for Concrete mix" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Archive" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(api.count(key)).toBe(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Archive" }));
    await waitFor(() => {
      expect(api.count(key)).toBe(1);
    });
  });

  it("shows an error with a retry when the list fails", async () => {
    let fail = true;
    stubApi({
      ...base,
      [ITEMS]: () =>
        fail ? errorResponse(500, "server_error", "boom") : jsonResponse(page([mix])),
    });
    await openPage();
    expect(await screen.findByText("We couldn't load the catalog items.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Concrete mix")).toBeInTheDocument();
  });

  it("loads the next page", async () => {
    setViewport("desktop");
    const api = stubApi({
      ...base,
      [ITEMS]: (request) =>
        new URL(request.url).searchParams.get("cursor")
          ? jsonResponse({ items: [labor], next_cursor: null, total_count: 2 })
          : jsonResponse({ items: [mix], next_cursor: "c2", total_count: 2 }),
    });
    await openPage();
    await screen.findByText("Concrete mix");
    await userEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("Framing crew")).toBeInTheDocument();
    expect(api.count(ITEMS)).toBe(2);
  });
});
