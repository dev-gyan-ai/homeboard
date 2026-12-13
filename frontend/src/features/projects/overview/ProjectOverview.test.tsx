import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi, type Handler } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { makeOverview, makeProject, projectId, withoutMoney } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import type { Project } from "../options";

const GET = `GET /api/v1/projects/${projectId}`;
const STATUS = `POST /api/v1/projects/${projectId}/status`;
const PATCH = `PATCH /api/v1/projects/${projectId}`;
const DELETE = `DELETE /api/v1/projects/${projectId}`;
const LIST = "GET /api/v1/projects";
const PEOPLE = `GET /api/v1/projects/${projectId}/people`;
const OVERVIEW = `GET /api/v1/projects/${projectId}/overview`;

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

beforeEach(() => {
  vi.mocked(toast.success).mockClear();
  document.cookie = "csrf_token=test-csrf; path=/";
});

function openOverview(
  role: BuilderRole,
  project: Project = makeProject(),
  extra: Record<string, Handler> = {},
) {
  let current = project;
  const stub = stubApi({
    [GET]: () => jsonResponse(current),
    [OVERVIEW]: () => jsonResponse(makeOverview(current)),
    [LIST]: () => jsonResponse({ items: [], next_cursor: null }),
    [PEOPLE]: () => jsonResponse({ team: [], clients: [] }),
    ...extra,
  });
  const view = renderRoute(`/projects/${projectId}`, signedInAs(role));
  return {
    stub,
    ...view,
    setProject: (next: Project) => {
      current = next;
    },
  };
}

async function overview() {
  return screen.findByRole("region", { name: "Job dashboard" });
}

describe("overview facts", () => {
  it("shows the number, address with maps link, dates, contract type and value", async () => {
    openOverview("owner");
    const section = await overview();
    const facts = within(section);
    expect(facts.getByText("P-0001")).toBeInTheDocument();
    expect(facts.getByText("12 Oak St, Springfield, IL 62701")).toBeInTheDocument();
    expect(facts.getByRole("link", { name: /Open in maps/ })).toHaveAttribute(
      "href",
      expect.stringContaining("https://www.google.com/maps/search/?api=1&query="),
    );
    expect(facts.getByText("Mar 1, 2027")).toBeInTheDocument();
    expect(facts.getByText("Jun 30, 2027")).toBeInTheDocument();
    expect(facts.getByText("Fixed price")).toBeInTheDocument();
    expect(facts.getByText("$125,000.50")).toBeInTheDocument();
  });

  it("Field sees the contract type but never the contract value (AC9)", async () => {
    openOverview("field", withoutMoney(makeProject()));
    const section = await overview();
    expect(within(section).queryByText("Contract value")).not.toBeInTheDocument();
    expect(within(section).queryByText(/\$/)).not.toBeInTheDocument();
    // The contract type isn't a financial figure: every role that sees the project sees it.
    expect(within(section).getByText("Contract type")).toBeInTheDocument();
    expect(within(section).getByText("Fixed price")).toBeInTheDocument();
  });

  it("unset facts read Not set", async () => {
    openOverview(
      "owner",
      makeProject({
        contract_value: null,
        contract_type: null,
        start_date: null,
        projected_completion_date: null,
      }),
    );
    const section = await overview();
    expect(within(section).getAllByText("Not set")).toHaveLength(4);
  });
});

describe("status (AC6)", () => {
  it("a manager changes the status; the change is sent and shown", async () => {
    const user = userEvent.setup();
    const changed = makeProject({ status: "in_progress" });
    const { stub, setProject } = openOverview("project_manager", makeProject(), {
      [STATUS]: () => {
        setProject(changed);
        return jsonResponse(changed);
      },
    });
    await overview();
    const select = screen.getByRole("combobox", { name: "Status" });
    expect(select).toHaveValue("pre_construction");
    expect(select).toHaveClass("h-11");
    await user.selectOptions(select, "In progress");
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith("Status changed to In progress.");
    });
    const call = stub.calls.find((c) => c.key === STATUS);
    expect(await call?.request.clone().json()).toEqual({ status: "in_progress" });
    expect(select).toHaveValue("in_progress");
    const header = screen.getByRole("heading", { level: 1, name: "Oak Street kitchen" });
    expect(within(header.parentElement as HTMLElement).getByText("In progress")).toBeVisible();
  });

  it("closing drops the overdue badge at once, before the overview refetch lands", async () => {
    const user = userEvent.setup();
    const closed = makeProject({ status: "closed" });
    const overdue = {
      org_today: "2027-02-01",
      state: "overdue" as const,
      days_until_start: null,
      days_remaining: null,
      overdue_days: 4,
    };
    const { setProject } = openOverview("owner", makeProject(), {
      [OVERVIEW]: () => jsonResponse(makeOverview(makeProject(), { timeline: overdue })),
      [STATUS]: () => {
        setProject(closed);
        return jsonResponse(closed);
      },
    });
    const section = within(await overview());
    expect(await section.findByText("Overdue by 4 days")).toBeVisible();
    await user.selectOptions(section.getByRole("combobox", { name: "Status" }), "Closed");
    await waitFor(() => {
      expect(section.queryByText("Overdue by 4 days")).not.toBeInTheDocument();
    });
  });

  it("a failed change shows an error, keeps the old status and never a success", async () => {
    const user = userEvent.setup();
    openOverview("owner", makeProject(), {
      [STATUS]: () => new Response(null, { status: 500 }),
    });
    await overview();
    const select = screen.getByRole("combobox", { name: "Status" });
    await user.selectOptions(select, "Closed");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn't change the status. Please try again.",
    );
    expect(select).toHaveValue("pre_construction");
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("a 403 says the user can't change it", async () => {
    const user = userEvent.setup();
    openOverview("owner", makeProject(), {
      [STATUS]: () => errorResponse(403, "permission_denied", "Missing permission projects.manage"),
    });
    await overview();
    await user.selectOptions(screen.getByRole("combobox", { name: "Status" }), "Warranty");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "You don't have permission to change the status.",
    );
    expect(screen.queryByText(/projects\.manage/)).not.toBeInTheDocument();
  });

  it.each(["office", "field"] as const)(
    "%s sees the status read-only and no Edit or Archive (AC8)",
    async (role) => {
      openOverview(role, role === "field" ? withoutMoney(makeProject()) : makeProject());
      const section = await overview();
      expect(within(section).getByText("Pre-construction")).toBeInTheDocument();
      expect(screen.queryByRole("combobox", { name: "Status" })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Archive" })).not.toBeInTheDocument();
    },
  );
});

describe("archive (AC7)", () => {
  it("asks first, archives, then returns to the list", async () => {
    const user = userEvent.setup();
    const { stub, router } = openOverview("owner", makeProject(), { [DELETE]: noContent });
    await overview();
    await user.click(screen.getByRole("button", { name: "Archive" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Archive Oak Street kitchen?" });
    expect(stub.count(DELETE)).toBe(0);
    await user.click(within(dialog).getByRole("button", { name: "Archive project" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/projects");
    });
    expect(stub.count(DELETE)).toBe(1);
    expect(toast.success).toHaveBeenCalledWith("Oak Street kitchen archived.");
  });

  it("Cancel archives nothing", async () => {
    const user = userEvent.setup();
    const { stub } = openOverview("owner", makeProject(), { [DELETE]: noContent });
    await overview();
    await user.click(screen.getByRole("button", { name: "Archive" }));
    const dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });
    expect(stub.count(DELETE)).toBe(0);
  });

  it("a failed archive (empty-body 500) stays put with an error", async () => {
    const user = userEvent.setup();
    const { router } = openOverview("owner", makeProject(), {
      [DELETE]: () => new Response(null, { status: 500 }),
    });
    await overview();
    await user.click(screen.getByRole("button", { name: "Archive" }));
    const dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Archive project" }));
    expect(
      await within(dialog).findByText("We couldn't archive the project. Please try again."),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/projects/${projectId}`);
    expect(toast.success).not.toHaveBeenCalled();
  });
});

describe("edit (AC1, AC3)", () => {
  it("opens prefilled and sends only the changed fields", async () => {
    const user = userEvent.setup();
    const renamed = makeProject({ name: "Oak Street kitchen and bath" });
    const { stub, setProject } = openOverview("owner", makeProject(), {
      [PATCH]: () => {
        setProject(renamed);
        return jsonResponse(renamed);
      },
    });
    await overview();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit project" });
    const form = within(dialog);
    expect(form.getByLabelText("Project number")).toHaveValue("P-0001");
    expect(form.getByLabelText("Contract value ($)")).toHaveValue("125000.50");
    expect(form.getByLabelText("Contract type")).toHaveValue("fixed_price");
    expect(form.getByLabelText("Start date")).toHaveValue("2027-03-01");
    await user.type(form.getByLabelText("Project name"), " and bath");
    await user.click(form.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    const call = stub.calls.find((c) => c.key === PATCH);
    expect(await call?.request.clone().json()).toEqual({ name: "Oak Street kitchen and bath" });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Oak Street kitchen and bath" }),
    ).toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith("Project saved.");
  });

  it("clearing the contract value sends null; a changed city sends the whole address", async () => {
    const user = userEvent.setup();
    const { stub } = openOverview("owner", makeProject(), {
      [PATCH]: () => jsonResponse(makeProject()),
    });
    await overview();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const form = within(await screen.findByRole("dialog", { name: "Edit project" }));
    await user.clear(form.getByLabelText("Contract value ($)"));
    await user.clear(form.getByLabelText("City"));
    await user.type(form.getByLabelText("City"), "Shelbyville");
    await user.click(form.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(stub.count(PATCH)).toBe(1);
    });
    const call = stub.calls.find((c) => c.key === PATCH);
    expect(await call?.request.clone().json()).toEqual({
      contract_value: null,
      address: { street: "12 Oak St", city: "Shelbyville", state: "IL", postal_code: "62701" },
    });
  });

  it("an existing number can't be cleared", async () => {
    const user = userEvent.setup();
    const { stub } = openOverview("owner", makeProject(), {
      [PATCH]: () => jsonResponse(makeProject()),
    });
    await overview();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const form = within(await screen.findByRole("dialog", { name: "Edit project" }));
    await user.clear(form.getByLabelText("Project number"));
    await user.click(form.getByRole("button", { name: "Save changes" }));
    expect(await form.findByText("Project number can't be empty.")).toBeInTheDocument();
    expect(form.getByLabelText("Project number")).toHaveFocus();
    expect(stub.count(PATCH)).toBe(0);
  });

  it("saving with no changes just closes", async () => {
    const user = userEvent.setup();
    const { stub } = openOverview("owner");
    await overview();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const form = within(await screen.findByRole("dialog", { name: "Edit project" }));
    await user.click(form.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(stub.count(PATCH)).toBe(0);
  });

  it("a 404 while saving explains the project is gone", async () => {
    const user = userEvent.setup();
    openOverview("owner", makeProject(), {
      [PATCH]: () => errorResponse(404, "not_found", "Not found"),
    });
    await overview();
    await user.click(screen.getByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit project" });
    await user.type(within(dialog).getByLabelText("Project name"), "!");
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    expect(
      await within(dialog).findByText("This project no longer exists. It may have been archived."),
    ).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
  });
});
