import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, stubApi, type Handler } from "@/test/api";
import { currentOrg, meWith, membership, orgA, signedInAs, ROLE_PERMISSIONS } from "@/test/orgs";
import { makeProject } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";

const LIST = "GET /api/v1/projects";
const CREATE = "POST /api/v1/projects";

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

beforeEach(() => {
  vi.mocked(toast.success).mockClear();
  document.cookie = "csrf_token=test-csrf; path=/";
});

function openCreate(create: Handler, options = signedInAs("owner")) {
  const stub = stubApi({
    [LIST]: () => jsonResponse({ items: [], next_cursor: null }),
    [CREATE]: create,
  });
  const view = renderRoute("/projects?new=true", options);
  return { stub, ...view };
}

async function dialog() {
  return within(await screen.findByRole("dialog", { name: "New project" }));
}

async function sentBody(stub: ReturnType<typeof stubApi>): Promise<unknown> {
  await waitFor(() => {
    expect(stub.count(CREATE)).toBe(1);
  });
  return stub.calls
    .find((c) => c.key === CREATE)
    ?.request.clone()
    .json();
}

describe("create a project (AC1)", () => {
  it("sends every field, money as the typed string, and closes with a success", async () => {
    const user = userEvent.setup();
    const created = makeProject({ number: "P-0007" });
    const { stub, router } = openCreate(() => jsonResponse(created, 201));
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak Street kitchen");
    await user.type(form.getByLabelText("Street"), "12 Oak St");
    await user.type(form.getByLabelText("City"), "Springfield");
    await user.type(form.getByLabelText("State"), "IL");
    await user.type(form.getByLabelText("Postal code"), "62701");
    await user.selectOptions(form.getByLabelText("Contract type"), "Fixed price");
    await user.type(form.getByLabelText("Contract value ($)"), "125000.5");
    fireEvent.change(form.getByLabelText("Start date"), { target: { value: "2027-03-01" } });
    fireEvent.change(form.getByLabelText("Projected completion"), {
      target: { value: "2027-06-30" },
    });
    const listCallsBefore = stub.count(LIST);
    await user.click(form.getByRole("button", { name: "Create project" }));

    expect(await sentBody(stub)).toEqual({
      name: "Oak Street kitchen",
      address: { street: "12 Oak St", city: "Springfield", state: "IL", postal_code: "62701" },
      contract_type: "fixed_price",
      contract_value: "125000.5",
      start_date: "2027-03-01",
      projected_completion_date: "2027-06-30",
    });
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith("Project P-0007 created.");
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(router.state.location.search).toEqual({});
    // The list is refreshed, so the new project appears in it.
    await waitFor(() => {
      expect(stub.count(LIST)).toBeGreaterThan(listCallsBefore);
    });
  });

  it("a name alone is enough; a blank number is left for the server to assign (AC2)", async () => {
    const user = userEvent.setup();
    const { stub } = openCreate(() => jsonResponse(makeProject(), 201));
    const form = await dialog();
    expect(
      form.getByText("Leave blank to number it automatically, like P-0001."),
    ).toBeInTheDocument();
    await user.type(form.getByLabelText("Project name"), "  Oak  ");
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(await sentBody(stub)).toEqual({ name: "Oak" });
  });

  it("sends a typed project number", async () => {
    const user = userEvent.setup();
    const { stub } = openCreate(() => jsonResponse(makeProject(), 201));
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak");
    await user.type(form.getByLabelText("Project number (optional)"), "J-2027-01");
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(await sentBody(stub)).toEqual({ name: "Oak", number: "J-2027-01" });
  });

  it("Cancel closes the dialog and clears new from the URL", async () => {
    const user = userEvent.setup();
    const { stub, router } = openCreate(() => jsonResponse(makeProject(), 201));
    const form = await dialog();
    await user.click(form.getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(router.state.location.search).toEqual({});
    expect(stub.count(CREATE)).toBe(0);
  });
});

describe("validation before sending (AC3)", () => {
  it("a missing name is flagged and focused; nothing is sent", async () => {
    const user = userEvent.setup();
    const { stub } = openCreate(() => jsonResponse(makeProject(), 201));
    const form = await dialog();
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(await form.findByText("Project name is required.")).toBeInTheDocument();
    const name = form.getByLabelText("Project name");
    expect(name).toHaveFocus();
    expect(name).toHaveAttribute("aria-invalid", "true");
    expect(name).toHaveAttribute("maxlength", "120");
    expect(stub.count(CREATE)).toBe(0);
  });

  it.each([
    ["12.345", "Use at most 2 decimal places"],
    ["-5", "Amount can't be negative"],
    ["12,5", "Enter an amount like 1250.00"],
  ])("contract value %s: %s", async (value, message) => {
    const user = userEvent.setup();
    const { stub } = openCreate(() => jsonResponse(makeProject(), 201));
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak");
    await user.type(form.getByLabelText("Contract value ($)"), value);
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(await form.findByText(message)).toBeInTheDocument();
    expect(form.getByLabelText("Contract value ($)")).toHaveFocus();
    expect(stub.count(CREATE)).toBe(0);
  });

  it("a completion date before the start is rejected", async () => {
    const user = userEvent.setup();
    const { stub } = openCreate(() => jsonResponse(makeProject(), 201));
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak");
    fireEvent.change(form.getByLabelText("Start date"), { target: { value: "2027-03-02" } });
    fireEvent.change(form.getByLabelText("Projected completion"), {
      target: { value: "2027-03-01" },
    });
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(
      await form.findByText("Projected completion can't be earlier than the start date."),
    ).toBeInTheDocument();
    expect(stub.count(CREATE)).toBe(0);
  });
});

describe("server answers", () => {
  it("a taken number (422 number_taken) is shown on the number field in plain words (AC2)", async () => {
    const user = userEvent.setup();
    openCreate(() =>
      errorResponse(422, "business_rule", "Invalid", {
        details: [
          {
            field: "body.number",
            code: "number_taken",
            message: "Project number P-0007 is already used.",
          },
        ],
      }),
    );
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak");
    await user.type(form.getByLabelText("Project number (optional)"), "P-0007");
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(
      await form.findByText(
        "This project number is already used. Choose another or leave it blank.",
      ),
    ).toBeInTheDocument();
    expect(form.getByLabelText("Project number (optional)")).toHaveFocus();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("server field codes map to plain wording, never the raw validator text", async () => {
    const user = userEvent.setup();
    openCreate(() =>
      errorResponse(422, "validation_error", "Invalid", {
        details: [
          {
            field: "body.contract_value",
            code: "money_too_precise",
            message: "Value error, decimal_places",
          },
          {
            field: "body.projected_completion_date",
            code: "completion_before_start",
            message: "raw text",
          },
          { field: "body.address.city", code: "string_too_long", message: "String should have" },
        ],
      }),
    );
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak");
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(await form.findByText("Use at most 2 decimal places")).toBeInTheDocument();
    expect(
      form.getByText("Projected completion can't be earlier than the start date."),
    ).toBeInTheDocument();
    expect(form.getByText("Use at most 100 characters.")).toBeInTheDocument();
    expect(form.queryByText(/Value error|raw text|String should have/)).not.toBeInTheDocument();
    // Focus goes to the first field in screen order.
    expect(form.getByLabelText("City")).toHaveFocus();
  });

  it("a 403 explains the permission and shows no success", async () => {
    const user = userEvent.setup();
    openCreate(() =>
      errorResponse(403, "permission_denied", "Missing permission: projects.manage"),
    );
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak");
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(
      await form.findByText("You don't have permission to create projects."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/projects\.manage/)).not.toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("an empty-body 502 is a failure: the dialog stays open with an error", async () => {
    const user = userEvent.setup();
    openCreate(() => new Response(null, { status: 502 }));
    const form = await dialog();
    await user.type(form.getByLabelText("Project name"), "Oak");
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(
      await form.findByText("We couldn't save the project. Please try again."),
    ).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
    expect(form.getByLabelText("Project name")).toHaveValue("Oak");
  });
});

describe("money visibility in the form (AC9)", () => {
  it("a role that manages projects but can't see money gets no contract value", async () => {
    const user = userEvent.setup();
    const permissions = ROLE_PERMISSIONS.project_manager.filter((p) => p !== "financials.view");
    const { stub } = openCreate(() => jsonResponse(makeProject(), 201), {
      me: meWith([membership(orgA, "project_manager")], orgA.id),
      currentOrgs: [currentOrg(orgA, "project_manager", permissions)],
    });
    const form = await dialog();
    expect(form.queryByLabelText("Contract value ($)")).not.toBeInTheDocument();
    // The contract type isn't a financial figure: projects.manage is enough to set it.
    await user.selectOptions(form.getByLabelText("Contract type"), "Cost-plus");
    await user.type(form.getByLabelText("Project name"), "Oak");
    await user.click(form.getByRole("button", { name: "Create project" }));
    expect(await sentBody(stub)).toEqual({ name: "Oak", contract_type: "cost_plus" });
  });
});

describe("mobile form (AC12)", () => {
  it("is one column of 44 px fields with native date pickers and a decimal keypad", async () => {
    openCreate(() => jsonResponse(makeProject(), 201));
    const form = await dialog();
    for (const label of ["Project name", "Street", "City", "Contract value ($)", "Start date"]) {
      expect(form.getByLabelText(label)).toHaveClass("h-11");
    }
    expect(form.getByLabelText("Contract type")).toHaveClass("h-11");
    expect(form.getByLabelText("Start date")).toHaveAttribute("type", "date");
    expect(form.getByLabelText("Projected completion")).toHaveAttribute("type", "date");
    expect(form.getByLabelText("Contract value ($)")).toHaveAttribute("inputmode", "decimal");
    // Grids are a single column until md.
    const cityRow = form.getByLabelText("City").closest(".grid");
    expect(cityRow).toHaveClass("grid-cols-1");
    // Full-screen sheet below md.
    expect(screen.getByRole("dialog")).toHaveClass("h-dvh", "rounded-none", "md:max-w-2xl");
    expect(form.getByRole("button", { name: "Create project" })).toHaveClass("h-11");
    expect(form.getByRole("button", { name: "Cancel" })).toHaveClass("h-11");
  });
});
