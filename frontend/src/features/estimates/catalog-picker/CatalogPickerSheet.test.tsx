import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { stubApi } from "@/test/api";
import { testOrgId } from "@/test/render";
import { jsonResponse } from "@/test/render";
import { ITEMS, labor, mix, page } from "@/features/catalog/items/testData";
import { CatalogPickerSheet, type CatalogPickerSheetProps } from "./CatalogPickerSheet";

vi.mock("@tanstack/react-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@tanstack/react-router")>()),
  useRouteContext: () => ({ orgId: testOrgId }),
  Link: ({ to, children }: { to: string; children: React.ReactNode }) => (
    <a href={to}>{children}</a>
  ),
}));

function renderSheet(props: Partial<CatalogPickerSheetProps> = {}) {
  const onConfirm = vi.fn(() => Promise.resolve());
  const onOpenChange = vi.fn();
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <CatalogPickerSheet
        open
        onOpenChange={onOpenChange}
        groups={[{ id: "g-1", name: "Demolition" }]}
        onConfirm={onConfirm}
        {...props}
      />
    </QueryClientProvider>,
  );
  return { onConfirm, onOpenChange };
}

const withItems = () => stubApi({ [ITEMS]: () => jsonResponse(page([mix, labor])) });

describe("CatalogPickerSheet (S2-007 AC1, AC5, AC8, AC9)", () => {
  it("lists active items with a 44 px row, code, unit and 2-decimal cost (AC8)", async () => {
    const api = withItems();
    renderSheet();
    expect(await screen.findByText("Concrete mix")).toBeInTheDocument();
    expect(screen.getByText(/03 · Material · CY · \$1,000\.50/)).toBeInTheDocument();
    const url = new URL(api.calls[0]?.request.url ?? "");
    expect(url.searchParams.get("include_archived")).toBe("false");
    expect(screen.getByRole("checkbox", { name: "Concrete mix" }).closest("div")).toHaveClass(
      "min-h-11",
    );
  });

  it("is full screen below md with a sticky search and a sticky footer button (AC8)", async () => {
    withItems();
    renderSheet();
    await screen.findByText("Concrete mix");
    expect(screen.getByTestId("catalog-picker")).toHaveClass("w-full", "md:max-w-lg");
    expect(screen.getByLabelText("Search items").parentElement?.parentElement).toHaveClass(
      "sticky",
    );
    expect(screen.getByRole("button", { name: "Add 0 items" }).parentElement).toHaveClass("sticky");
  });

  it("searches by name (debounced) and filters by cost type through the API (AC1)", async () => {
    const api = withItems();
    renderSheet();
    await screen.findByText("Concrete mix");
    await userEvent.type(screen.getByLabelText("Search items"), "frame");
    await userEvent.selectOptions(screen.getByLabelText("Cost type"), "labor");
    await waitFor(() => {
      const last = new URL(api.calls.at(-1)?.request.url ?? "");
      expect(last.searchParams.get("q")).toBe("frame");
      expect(last.searchParams.get("cost_type")).toBe("labor");
    });
  });

  it("counts the selection, shows quantity strings and confirms in the order chosen (AC1, AC5)", async () => {
    withItems();
    const { onConfirm } = renderSheet();
    await userEvent.click(await screen.findByRole("checkbox", { name: "Framing crew" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Concrete mix" }));
    const qty = screen.getByLabelText("Quantity for Concrete mix");
    expect(qty).toHaveValue("1");
    await userEvent.clear(qty);
    await userEvent.type(qty, "2.5");
    await userEvent.click(screen.getByRole("button", { name: "Add 2 items" }));
    expect(onConfirm).toHaveBeenCalledWith({
      groupId: "g-1",
      newGroupName: null,
      items: [
        { catalogItemId: "i-2", quantity: "1" },
        { catalogItemId: "i-1", quantity: "2.5" },
      ],
    });
  });

  it("blocks an invalid quantity (more than 3 decimals) (AC5)", async () => {
    withItems();
    renderSheet();
    await userEvent.click(await screen.findByRole("checkbox", { name: "Concrete mix" }));
    const qty = screen.getByLabelText("Quantity for Concrete mix");
    await userEvent.clear(qty);
    expect(screen.getByRole("button", { name: "Add 1 item" })).toBeDisabled();
  });

  it("sends a new group name, or none for General (AC1)", async () => {
    withItems();
    const { onConfirm } = renderSheet();
    await userEvent.click(await screen.findByRole("checkbox", { name: "Concrete mix" }));
    await userEvent.selectOptions(screen.getByLabelText("Add to group"), "New group…");
    await userEvent.type(screen.getByLabelText("New group name"), "Kitchen");
    await userEvent.click(screen.getByRole("button", { name: "Add 1 item" }));
    expect(onConfirm).toHaveBeenCalledWith({
      groupId: null,
      newGroupName: "Kitchen",
      items: [{ catalogItemId: "i-1", quantity: "1" }],
    });
  });

  it("hides the group picker with no groups and allowNewGroup=false, and uses confirmLabel", async () => {
    withItems();
    const { onConfirm } = renderSheet({
      groups: [],
      allowNewGroup: false,
      confirmLabel: (n) => `Add ${String(n)} to change order`,
    });
    await userEvent.click(await screen.findByRole("checkbox", { name: "Concrete mix" }));
    expect(screen.queryByLabelText("Add to group")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add 1 to change order" }));
    expect(onConfirm).toHaveBeenCalledWith({
      groupId: null,
      newGroupName: null,
      items: [{ catalogItemId: "i-1", quantity: "1" }],
    });
  });

  it("stays open and shows the error when onConfirm rejects (AC5)", async () => {
    withItems();
    const { onOpenChange } = renderSheet({
      onConfirm: () => Promise.reject(new Error("boom")),
      errorMessage: () => "Plain wording",
    });
    await userEvent.click(await screen.findByRole("checkbox", { name: "Concrete mix" }));
    await userEvent.click(screen.getByRole("button", { name: "Add 1 item" }));
    expect(await screen.findByText("Plain wording")).toBeInTheDocument();
    expect(onOpenChange).not.toHaveBeenCalledWith(false);
    expect(screen.getByRole("button", { name: "Add 1 item" })).toBeEnabled();
  });

  it("shows Your catalog is empty with a link to Items (AC9)", async () => {
    stubApi({ [ITEMS]: () => jsonResponse(page([])) });
    renderSheet();
    expect(await screen.findByText("Your catalog is empty")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to Items" })).toHaveAttribute(
      "href",
      "/catalog/items",
    );
  });

  it("shows No items match when a search finds nothing (AC9)", async () => {
    stubApi({
      [ITEMS]: (request) =>
        new URL(request.url).searchParams.get("q")
          ? jsonResponse(page([]))
          : jsonResponse(page([mix])),
    });
    renderSheet();
    await screen.findByText("Concrete mix");
    await userEvent.type(screen.getByLabelText("Search items"), "zzz");
    expect(await screen.findByText("No items match")).toBeInTheDocument();
    expect(screen.queryByText("Your catalog is empty")).not.toBeInTheDocument();
  });

  it("explains a disabled Add when a hidden selection has a bad quantity and can clear it", async () => {
    stubApi({
      [ITEMS]: (request) =>
        new URL(request.url).searchParams.get("q")
          ? jsonResponse(page([labor]))
          : jsonResponse(page([mix])),
    });
    renderSheet();
    await userEvent.click(await screen.findByRole("checkbox", { name: "Concrete mix" }));
    await userEvent.clear(screen.getByLabelText("Quantity for Concrete mix"));
    await userEvent.type(screen.getByLabelText("Search items"), "frame");
    await screen.findByRole("checkbox", { name: "Framing crew" });
    expect(screen.queryByLabelText("Quantity for Concrete mix")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add 1 item" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("invalid quantity");
    await userEvent.click(screen.getByRole("button", { name: "Clear selection" }));
    expect(screen.getByRole("button", { name: "Add 0 items" })).toBeDisabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
