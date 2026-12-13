import { screen, within } from "@testing-library/react";
import { stubApi } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { makeOverview, makeProject, projectId, withoutMoney } from "@/test/projects";
import { jsonResponse, renderRoute } from "@/test/render";
import type { Project } from "../options";
import type { ProjectOverviewData, ProjectTimeline } from "./api";
import { timelineText } from "./timelineText";

const GET = `GET /api/v1/projects/${projectId}`;
const OVERVIEW = `GET /api/v1/projects/${projectId}/overview`;
const LIST = "GET /api/v1/projects";
const PEOPLE = `GET /api/v1/projects/${projectId}/people`;

function open(role: BuilderRole, project: Project, overrides: Partial<ProjectOverviewData> = {}) {
  stubApi({
    [GET]: () => jsonResponse(project),
    [OVERVIEW]: () => jsonResponse(makeOverview(project, overrides)),
    [LIST]: () => jsonResponse({ items: [], next_cursor: null }),
    [PEOPLE]: () => jsonResponse({ team: [], clients: [] }),
  });
  return renderRoute(`/projects/${projectId}`, signedInAs(role));
}

async function dashboard() {
  return within(await screen.findByRole("region", { name: "Job dashboard" }));
}

const SOON_ORDER = [
  "Schedule",
  "Tasks",
  "Daily logs and photos",
  "Change orders",
  "Invoices",
  "Budget",
];

describe("header (AC1, AC10)", () => {
  it("shows the clients and manager", async () => {
    open("owner", makeProject(), {
      people: {
        team: [],
        clients: [
          {
            contact_id: "c1",
            display_name: "Casey Client",
            phone: null,
            is_archived: false,
          },
        ],
      },
    });
    const view = await dashboard();
    expect(view.getByText("Casey Client")).toBeInTheDocument();
    expect(view.getByText("Project manager")).toBeInTheDocument();
    expect(view.getByText("Ada Builder")).toBeInTheDocument();
    expect(view.getByText("Starts in 28 days")).toBeInTheDocument();
  });

  it("no current manager reads No manager assigned", async () => {
    open("owner", makeProject(), { manager: null });
    const view = await dashboard();
    expect(view.getByText("Project manager")).toBeInTheDocument();
    expect(view.getByText("No manager assigned")).toBeInTheDocument();
    expect(view.queryByText("Ada Builder")).not.toBeInTheDocument();
  });

  it("no clients reads No client assigned; no address hides the maps link", async () => {
    open(
      "owner",
      makeProject({ address: { street: null, city: null, state: null, postal_code: null } }),
    );
    const view = await dashboard();
    expect(view.getByText("No client assigned")).toBeInTheDocument();
    expect(view.getByText("No address")).toBeInTheDocument();
    expect(view.queryByRole("link", { name: /Open in maps/ })).not.toBeInTheDocument();
  });

  it("no dates reads No dates set", async () => {
    open("owner", makeProject({ start_date: null, projected_completion_date: null }), {
      timeline: {
        org_today: "2027-02-01",
        state: "no_dates",
        days_until_start: null,
        days_remaining: null,
        overdue_days: null,
      },
    });
    expect(await (await dashboard()).findByText("No dates set")).toBeInTheDocument();
  });
});

describe("timelineText (AC3)", () => {
  const base: ProjectTimeline = {
    org_today: "2027-02-01",
    state: "in_progress",
    days_until_start: null,
    days_remaining: null,
    overdue_days: null,
  };
  it.each([
    [{ state: "overdue", overdue_days: 3 }, "Overdue by 3 days"],
    [{ state: "overdue", overdue_days: 1 }, "Overdue by 1 day"],
    [{ state: "in_progress", days_remaining: 12 }, "12 days remaining"],
    [{ state: "in_progress", days_remaining: 1 }, "1 day remaining"],
    [{ state: "in_progress", days_remaining: 0 }, "Due today"],
    [{ state: "not_started", days_until_start: 1 }, "Starts in 1 day"],
    [{ state: "no_dates" }, "No dates set"],
    [{ state: "not_started", days_until_start: null }, null],
    [{ state: "closed" }, null],
  ] as const)("%j gives %s", (patch, text) => {
    expect(timelineText({ ...base, ...patch })).toBe(text);
  });
});

describe("contract card (AC2)", () => {
  it("is shown to Office with the amount", async () => {
    open("office", makeProject());
    const view = await dashboard();
    expect(view.getByRole("heading", { name: "Contract" })).toBeInTheDocument();
    expect(view.getAllByText("$125,000.50").length).toBeGreaterThan(0);
  });

  it("is absent for Field", async () => {
    open("field", withoutMoney(makeProject()));
    const view = await dashboard();
    expect(view.queryByRole("heading", { name: "Contract" })).not.toBeInTheDocument();
    expect(view.queryByText(/\$/)).not.toBeInTheDocument();
  });
});

describe("placeholders and files (AC5, AC6)", () => {
  it("shows every slot in order, Available soon, without digits", async () => {
    open("owner", makeProject());
    const view = await dashboard();
    const titles = SOON_ORDER.map((name) => view.getByRole("heading", { name }));
    for (let i = 1; i < titles.length; i++) {
      const prev = titles[i - 1];
      const cur = titles[i];
      if (!prev || !cur) throw new Error("missing card");
      expect(prev.compareDocumentPosition(cur) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    for (const name of SOON_ORDER) {
      const card = view.getByRole("heading", { name }).closest("[aria-label]");
      if (!(card instanceof HTMLElement)) throw new Error("no card");
      expect(within(card).getByText("Available soon")).toBeInTheDocument();
      expect(card.textContent).not.toMatch(/\d/);
    }
  });

  it("hides Invoices and Budget from Field", async () => {
    open("field", withoutMoney(makeProject()));
    const view = await dashboard();
    expect(view.getByRole("heading", { name: "Change orders" })).toBeInTheDocument();
    expect(view.queryByRole("heading", { name: "Invoices" })).not.toBeInTheDocument();
    expect(view.queryByRole("heading", { name: "Budget" })).not.toBeInTheDocument();
  });

  it("the Files card links to the Files tab", async () => {
    open("owner", makeProject());
    const view = await dashboard();
    expect(view.getByRole("link", { name: "Open project files" })).toHaveAttribute(
      "href",
      `/projects/${projectId}/files`,
    );
    expect(view.getByRole("link", { name: "Open project files" })).toHaveClass("min-h-11");
  });
});
