import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { setViewport } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import { COST_CODES, TREE, concrete } from "../cost-codes/testData";
import { CREATE_ITEM, ITEMS, makeItem, mix, page } from "./testData";

const base = { [COST_CODES]: () => jsonResponse(TREE), [ITEMS]: () => jsonResponse(page([mix])) };

async function openAddDialog() {
  setViewport("desktop");
  renderRoute("/catalog/items", signedInAs("owner"));
  await screen.findByText("Concrete mix");
  await userEvent.click(screen.getAllByRole("button", { name: "Add item" })[0] as HTMLElement);
  return screen.findByRole("dialog", { name: "Add item" });
}

async function fillValid(dialog: HTMLElement) {
  await userEvent.type(within(dialog).getByLabelText("Name"), "  Rebar  ");
  await userEvent.click(within(dialog).getByRole("button", { name: /^Cost code:/ }));
  const picker = await screen.findByRole("list", { name: "Cost codes" });
  await userEvent.click(within(picker).getByRole("button", { name: /03 Concrete/ }));
  await userEvent.selectOptions(within(dialog).getByLabelText("Cost type"), "material");
  await userEvent.type(within(dialog).getByLabelText("Unit"), "LF");
  await userEvent.type(within(dialog).getByLabelText("Unit cost"), "2.5");
}

describe("Item form (S2-004 AC1, AC2, AC11, AC12)", () => {
  it("uses a numeric keypad on money and percent fields and a fixed cost type list", async () => {
    stubApi(base);
    const dialog = await openAddDialog();
    expect(within(dialog).getByLabelText("Unit cost")).toHaveAttribute("inputmode", "decimal");
    expect(within(dialog).getByLabelText("Default markup (optional)")).toHaveAttribute(
      "inputmode",
      "decimal",
    );
    const options = within(dialog)
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(options).toEqual([
      "Choose a type",
      "Labor",
      "Material",
      "Subcontractor",
      "Equipment",
      "Other",
    ]);
  });

  it("sends money and percent as strings and an empty markup as null", async () => {
    const api = stubApi({
      ...base,
      [CREATE_ITEM]: () => jsonResponse(makeItem({ id: "new" }), 201),
    });
    const dialog = await openAddDialog();
    await fillValid(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Add item" }));
    await waitFor(() => {
      expect(api.count(CREATE_ITEM)).toBe(1);
    });
    const call = api.calls.find((c) => c.key === CREATE_ITEM);
    expect(await call?.request.clone().json()).toEqual({
      name: "Rebar",
      cost_code_id: concrete.id,
      cost_type: "material",
      unit: "LF",
      unit_cost: "2.5",
      default_markup_pct: null,
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Add item" })).not.toBeInTheDocument();
    });
  });

  it("validates required fields before calling the API", async () => {
    const api = stubApi(base);
    const dialog = await openAddDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Add item" }));
    expect(await within(dialog).findByText("Enter a name.")).toBeInTheDocument();
    expect(within(dialog).getByText("Pick a cost code.")).toBeInTheDocument();
    expect(within(dialog).getByText("Pick a cost type.")).toBeInTheDocument();
    expect(within(dialog).getByText("Enter a unit, such as sq ft or ea.")).toBeInTheDocument();
    expect(within(dialog).getByText("Enter a unit cost.")).toBeInTheDocument();
    expect(api.count(CREATE_ITEM)).toBe(0);
  });

  it("shows plain wording on the name field for a duplicate", async () => {
    stubApi({
      ...base,
      [CREATE_ITEM]: () =>
        errorResponse(422, "duplicate_item", "raw server text", {
          details: [{ field: "body.name", message: "raw server text", code: "duplicate_item" }],
        }),
    });
    const dialog = await openAddDialog();
    await fillValid(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Add item" }));
    expect(
      await within(dialog).findByText(
        "An item with this name already exists under this cost code.",
      ),
    ).toBeInTheDocument();
    expect(within(dialog).queryByText("raw server text")).not.toBeInTheDocument();
  });

  it("shows plain wording on the cost code field when the code is archived", async () => {
    stubApi({
      ...base,
      [CREATE_ITEM]: () =>
        errorResponse(422, "cost_code_archived", "raw", {
          details: [{ field: "body.cost_code_id", message: "raw", code: "cost_code_archived" }],
        }),
    });
    const dialog = await openAddDialog();
    await fillValid(dialog);
    await userEvent.click(within(dialog).getByRole("button", { name: "Add item" }));
    expect(
      await within(dialog).findByText("That cost code is archived. Pick an active one."),
    ).toBeInTheDocument();
  });

  it("edits and sends only the changed fields", async () => {
    const key = "PATCH /api/v1/catalog/items/i-1";
    const api = stubApi({ ...base, [key]: () => jsonResponse(mix) });
    setViewport("desktop");
    renderRoute("/catalog/items", signedInAs("owner"));
    await screen.findByText("Concrete mix");
    await userEvent.click(screen.getByRole("button", { name: "Actions for Concrete mix" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit item" });
    const cost = within(dialog).getByLabelText("Unit cost");
    await userEvent.clear(cost);
    await userEvent.type(cost, "1100");
    await userEvent.clear(within(dialog).getByLabelText("Default markup (optional)"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(api.count(key)).toBe(1);
    });
    const call = api.calls.find((c) => c.key === key);
    expect(await call?.request.clone().json()).toEqual({
      unit_cost: "1100",
      default_markup_pct: null,
    });
  });
});
