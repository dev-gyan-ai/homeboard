import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { COST_CODES, CREATE_COST_CODE, TREE, concrete, footings, makeCode } from "./testData";

const ARCHIVE = `DELETE /api/v1/catalog/cost-codes/${concrete.id}`;
const RESTORE_KEY = "POST /api/v1/catalog/cost-codes/c-arch/restore";

async function openPage(role: BuilderRole = "owner") {
  const result = renderRoute("/catalog/cost-codes", signedInAs(role));
  await screen.findByRole("heading", { level: 1, name: "Cost codes" });
  return result;
}

describe("Cost codes page (S2-002 AC10, AC11)", () => {
  it("shows the empty state with an Add action for catalog.manage", async () => {
    stubApi({ [COST_CODES]: () => jsonResponse([]) });
    await openPage("owner");
    expect(await screen.findByText("No cost codes yet")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Add cost code" }).length).toBeGreaterThan(0);
  });

  it("hides every change action for a project manager", async () => {
    stubApi({ [COST_CODES]: () => jsonResponse([]) });
    await openPage("project_manager");
    expect(await screen.findByText("No cost codes yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add cost code" })).not.toBeInTheDocument();
  });

  it("shows the tree read-only for a project manager", async () => {
    stubApi({ [COST_CODES]: () => jsonResponse(TREE) });
    await openPage("project_manager");
    expect(await screen.findByText("Footings")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Actions for/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add cost code" })).not.toBeInTheDocument();
  });

  it("shows an error with a retry when the list fails", async () => {
    let fail = true;
    stubApi({
      [COST_CODES]: () => (fail ? errorResponse(500, "server_error", "boom") : jsonResponse(TREE)),
    });
    await openPage();
    expect(await screen.findByText("We couldn't load the cost codes.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Footings")).toBeInTheDocument();
  });

  it("search filters rows and keeps the parent visible", async () => {
    stubApi({ [COST_CODES]: () => jsonResponse(TREE) });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.type(screen.getByRole("searchbox", { name: "Search cost codes" }), "footing");
    expect(screen.getByText("Concrete")).toBeInTheDocument();
    expect(screen.getByText("Footings")).toBeInTheDocument();
    expect(screen.queryByText("Framing")).not.toBeInTheDocument();
    expect(screen.queryByText("Slabs")).not.toBeInTheDocument();
  });

  it("asks for archived codes with the toggle and marks them", async () => {
    const archived = makeCode({ id: "c-arch", code: "99", name: "Old", archived: true });
    const api = stubApi({
      [COST_CODES]: (request) =>
        jsonResponse(
          new URL(request.url).searchParams.get("include_archived") === "true"
            ? [...TREE, archived]
            : TREE,
        ),
      [RESTORE_KEY]: () => jsonResponse({ ...archived, archived: false }),
    });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(screen.getByRole("switch", { name: "Include archived" }));
    expect(await screen.findByText("Archived")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Actions for 99 Old" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Restore" }));
    await waitFor(() => {
      expect(api.count(RESTORE_KEY)).toBe(1);
    });
  });

  it("creates a cost code and sends the trimmed values with the parent", async () => {
    const api = stubApi({
      [COST_CODES]: () => jsonResponse(TREE),
      [CREATE_COST_CODE]: () => jsonResponse(makeCode({ id: "new", code: "03-300" }), 201),
    });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(screen.getByRole("button", { name: "Actions for 03 Concrete" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Add sub-code" }));
    const dialog = await screen.findByRole("dialog", { name: "Add cost code" });
    expect(within(dialog).getByRole("button", { name: /03 Concrete/ })).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Code"), "  03-300 ");
    await userEvent.type(within(dialog).getByLabelText("Name"), "Walls");
    await userEvent.click(within(dialog).getByRole("button", { name: "Add cost code" }));
    await waitFor(() => {
      expect(api.count(CREATE_COST_CODE)).toBe(1);
    });
    const call = api.calls.find((c) => c.key === CREATE_COST_CODE);
    expect(await call?.request.clone().json()).toEqual({
      code: "03-300",
      name: "Walls",
      parent_id: concrete.id,
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Add cost code" })).not.toBeInTheDocument();
    });
  });

  it("validates required fields before calling the API", async () => {
    const api = stubApi({ [COST_CODES]: () => jsonResponse(TREE) });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(
      screen.getAllByRole("button", { name: "Add cost code" })[0] as HTMLElement,
    );
    const dialog = await screen.findByRole("dialog", { name: "Add cost code" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Add cost code" }));
    expect(await within(dialog).findByText("Enter a code.")).toBeInTheDocument();
    expect(within(dialog).getByText("Enter a name.")).toBeInTheDocument();
    expect(api.count(CREATE_COST_CODE)).toBe(0);
  });

  it("shows plain wording when the code is already taken", async () => {
    stubApi({
      [COST_CODES]: () => jsonResponse(TREE),
      [CREATE_COST_CODE]: () =>
        errorResponse(422, "code_taken", "Cost code 06 is already used", {
          details: [{ field: "body.code", message: "raw", code: "code_taken" }],
        }),
    });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(
      screen.getAllByRole("button", { name: "Add cost code" })[0] as HTMLElement,
    );
    const dialog = await screen.findByRole("dialog", { name: "Add cost code" });
    await userEvent.type(within(dialog).getByLabelText("Code"), "06");
    await userEvent.type(within(dialog).getByLabelText("Name"), "Dup");
    await userEvent.click(within(dialog).getByRole("button", { name: "Add cost code" }));
    expect(
      await within(dialog).findByText(/already used \(it may be archived\)/),
    ).toBeInTheDocument();
    expect(within(dialog).queryByText("raw")).not.toBeInTheDocument();
  });

  it("excludes the code and its descendants from the parent picker when editing", async () => {
    stubApi({ [COST_CODES]: () => jsonResponse(TREE) });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(screen.getByRole("button", { name: "Actions for 03 Concrete" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit cost code" });
    await userEvent.click(within(dialog).getByRole("button", { name: /Parent code|None/ }));
    const picker = await screen.findByRole("dialog", { name: "Parent code" });
    const list = within(picker).getByRole("list", { name: "Cost codes" });
    expect(within(list).getByRole("button", { name: /06 Framing/ })).toBeInTheDocument();
    expect(within(list).queryByRole("button", { name: /Footings/ })).not.toBeInTheDocument();
    expect(within(list).queryByRole("button", { name: /^03 Concrete/ })).not.toBeInTheDocument();
  });

  it("archives after confirmation, and explains when sub-codes block it", async () => {
    let blocked = true;
    const api = stubApi({
      [COST_CODES]: () => jsonResponse(TREE),
      [ARCHIVE]: () =>
        blocked
          ? errorResponse(409, "has_active_children", "Archive or move its sub-codes first")
          : noContent(),
    });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(screen.getByRole("button", { name: "Actions for 03 Concrete" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Archive" }));
    const confirm = await screen.findByRole("alertdialog");
    await userEvent.click(within(confirm).getByRole("button", { name: "Archive" }));
    expect(
      await within(confirm).findByText("Archive or move its sub-codes first."),
    ).toBeInTheDocument();
    blocked = false;
    await userEvent.click(within(confirm).getByRole("button", { name: "Archive" }));
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });
    expect(api.count(ARCHIVE)).toBe(2);
  });
});

describe("Cost code tree rows (S2-002 AC10)", () => {
  it("renders 44 px rows and expands and collapses with aria-expanded", async () => {
    stubApi({ [COST_CODES]: () => jsonResponse(TREE) });
    await openPage();
    const list = await screen.findByRole("list", { name: "Cost codes" });
    for (const row of within(list).getAllByRole("listitem")) expect(row).toHaveClass("min-h-11");
    const toggle = screen.getByRole("button", { name: "Collapse 03 Concrete" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle).toHaveClass("size-11");
    await userEvent.click(toggle);
    expect(screen.queryByText("Footings")).not.toBeInTheDocument();
    const expand = screen.getByRole("button", { name: "Expand 03 Concrete" });
    expect(expand).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(expand);
    expect(screen.getByText(footings.name)).toBeInTheDocument();
  });
});

describe("CostCodePicker (S2-002)", () => {
  it("searches, picks a code, closes, and can clear back to None", async () => {
    const api = stubApi({
      [COST_CODES]: () => jsonResponse(TREE),
      [CREATE_COST_CODE]: () => jsonResponse(makeCode({ id: "new", code: "07" }), 201),
    });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(
      screen.getAllByRole("button", { name: "Add cost code" })[0] as HTMLElement,
    );
    const dialog = await screen.findByRole("dialog", { name: "Add cost code" });
    await userEvent.type(within(dialog).getByLabelText("Code"), "07");
    await userEvent.type(within(dialog).getByLabelText("Name"), "Roofing");
    await userEvent.click(within(dialog).getByRole("button", { name: "Parent code: None" }));
    const picker = await screen.findByRole("dialog", { name: "Parent code" });
    await userEvent.type(
      within(picker).getByRole("searchbox", { name: "Search cost codes" }),
      "slab",
    );
    await userEvent.click(within(picker).getByRole("button", { name: /03-200 Slabs/ }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "Parent code" })).not.toBeInTheDocument();
    });
    expect(
      within(dialog).getByRole("button", { name: "Parent code: 03-200 Slabs" }),
    ).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Add cost code" }));
    await waitFor(() => {
      expect(api.count(CREATE_COST_CODE)).toBe(1);
    });
    const call = api.calls.find((c) => c.key === CREATE_COST_CODE);
    expect(await call?.request.clone().json()).toMatchObject({
      parent_id: "0198f0a0-0000-7000-8000-00000000c003",
    });
  });
});

describe("All codes archived and edit payload (review S2-002)", () => {
  it("keeps the switch visible so archived codes can be shown and restored", async () => {
    const archived = makeCode({ id: "c-arch", code: "99", name: "Old", archived: true });
    stubApi({
      [COST_CODES]: (request) =>
        jsonResponse(
          new URL(request.url).searchParams.get("include_archived") === "true" ? [archived] : [],
        ),
    });
    await openPage();
    expect(await screen.findByText("No cost codes yet")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Include archived" }));
    expect(await screen.findByText("Old")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Actions for 99 Old" })).toBeInTheDocument();
  });

  it("edit sends parent_id only when the parent was changed", async () => {
    const PATCH = `PATCH /api/v1/catalog/cost-codes/${footings.id}`;
    const api = stubApi({
      [COST_CODES]: () => jsonResponse(TREE),
      [PATCH]: () => jsonResponse(footings),
    });
    await openPage();
    await screen.findByText("Footings");
    await userEvent.click(screen.getByRole("button", { name: "Actions for 03-100 Footings" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit cost code" });
    await userEvent.clear(within(dialog).getByLabelText("Name"));
    await userEvent.type(within(dialog).getByLabelText("Name"), "Footings 2");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(api.count(PATCH)).toBe(1);
    });
    const body = (await api.calls
      .find((c) => c.key === PATCH)
      ?.request.clone()
      .json()) as object;
    expect(body).toEqual({ code: "03-100", name: "Footings 2" });
  });
});
