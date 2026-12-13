import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { makeFollowUp } from "@/features/leads/activity/testData";
import { errorResponse, stubApi, type Handler } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";

const LEADS = "GET /api/v1/dashboard/leads-summary";
const FOLLOW_UPS = "GET /api/v1/dashboard/follow-ups";
const JOBS = "GET /api/v1/dashboard/active-jobs";
const STARTED = "GET /api/v1/dashboard/getting-started";
const HEALTH = "GET /api/health";

const JOB_ID = "0198f0a0-0000-7000-8000-00000000f101";
const job = {
  id: JOB_ID,
  name: "Oak Street kitchen",
  number: "P-0001",
  client_names: ["Dana Client"],
  projected_completion_date: "2027-06-30",
  contract_value: "125000.50",
};
const jobWithoutMoney: Partial<typeof job> = { ...job };
delete jobWithoutMoney.contract_value;

const handlers = {
  [HEALTH]: () => jsonResponse({ status: "ok", version: "1.0.0", commit: null, database: true }),
  [LEADS]: () => jsonResponse({ new_count: 3, open_count: 7, open_value: "1250.50" }),
  [FOLLOW_UPS]: () =>
    jsonResponse({
      overdue_count: 1,
      due_today_count: 2,
      items: [
        makeFollowUp({ bucket: "overdue", due_on: "2026-12-10", lead_title: "Dana kitchen" }),
      ],
    }),
  [JOBS]: () => jsonResponse({ items: [job] }),
  [STARTED]: () => jsonResponse({ show: false }),
} satisfies Record<string, Handler>;

function open(role: BuilderRole, overrides: Record<string, Handler> = {}) {
  const stub = stubApi({ ...handlers, ...overrides });
  const view = renderRoute("/", signedInAs(role));
  return { stub, ...view };
}

describe("home dashboard cards", () => {
  it("shows the leads card with counts, value and filtered links (AC1)", async () => {
    open("owner");
    const card = await screen.findByTestId("card-leads");
    expect(await within(card).findByText("Open leads")).toBeInTheDocument();
    expect(within(card).getByText("$1,250.50")).toBeInTheDocument();
    const links = within(card).getAllByRole("link");
    expect(links[0]?.getAttribute("href")).toContain("/leads");
    expect(links[0]?.getAttribute("href")).toContain("new");
    expect(links[1]?.getAttribute("href")).toContain("proposal_sent");
  });

  it("hides leads and follow-up cards and never calls their endpoints without leads.manage (AC1, AC2)", async () => {
    const { stub } = open("office");
    await screen.findByTestId("card-active-jobs");
    expect(screen.queryByTestId("card-leads")).not.toBeInTheDocument();
    expect(screen.queryByTestId("card-follow-ups")).not.toBeInTheDocument();
    expect(stub.count(LEADS)).toBe(0);
    expect(stub.count(FOLLOW_UPS)).toBe(0);
  });

  it("lists follow-ups with an overdue badge and a link to all (AC2)", async () => {
    open("owner");
    const card = await screen.findByTestId("card-follow-ups");
    expect(await within(card).findByText("1 overdue · 2 due today")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: /Dana kitchen/ })).toBeInTheDocument();
    expect(within(card).getByText("Overdue")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "See all follow-ups" })).toHaveAttribute(
      "href",
      "/leads/follow-ups",
    );
  });

  it("lists active jobs with client, completion and contract value for finance roles (AC3)", async () => {
    open("owner");
    const card = await screen.findByTestId("card-active-jobs");
    const link = await within(card).findByRole("link", { name: /Oak Street kitchen/ });
    expect(link).toHaveAttribute("href", `/projects/${JOB_ID}`);
    expect(link).toHaveTextContent("P-0001");
    expect(link).toHaveTextContent("Dana Client");
    expect(link).toHaveTextContent("Jun 30, 2027");
    expect(link).toHaveTextContent("$125,000.50");
    expect(within(card).getByRole("link", { name: "All projects" })).toBeInTheDocument();
  });

  it("shows no contract value when the server omits it (Field, AC3)", async () => {
    const { stub } = open("field", { [JOBS]: () => jsonResponse({ items: [jobWithoutMoney] }) });
    const card = await screen.findByTestId("card-active-jobs");
    await within(card).findByText("Oak Street kitchen");
    expect(card).not.toHaveTextContent("$");
    expect(stub.count(LEADS)).toBe(0);
  });

  it("shows friendly empty states (AC9)", async () => {
    open("owner", {
      [LEADS]: () => jsonResponse({ new_count: 0, open_count: 0, open_value: "0.00" }),
      [FOLLOW_UPS]: () => jsonResponse({ overdue_count: 0, due_today_count: 0, items: [] }),
      [JOBS]: () => jsonResponse({ items: [] }),
    });
    expect(await screen.findByText("No follow-ups due")).toBeInTheDocument();
    expect(await screen.findByText("No new leads")).toBeInTheDocument();
    expect(await screen.findByText("No active jobs")).toBeInTheDocument();
  });

  it("shows 'Available soon' placeholders with no numbers; Cash due hidden for Field (AC4)", async () => {
    open("owner");
    for (const name of ["today-schedule", "overdue-items", "cash-due"]) {
      const card = await screen.findByTestId(`card-${name}`);
      expect(within(card).getByText("Available soon")).toBeInTheDocument();
      expect(card.textContent).not.toMatch(/\d/);
    }
  });

  it("hides Cash due without financials.view (AC4)", async () => {
    open("field");
    await screen.findByTestId("card-today-schedule");
    expect(screen.queryByTestId("card-cash-due")).not.toBeInTheDocument();
  });

  it("orders the cards Follow-ups, Leads, Active jobs for one column (AC8)", async () => {
    open("owner");
    await screen.findByTestId("card-active-jobs");
    const order = screen
      .getAllByTestId(/^card-/)
      .map((el) => el.getAttribute("data-testid"))
      .slice(0, 3);
    expect(order).toEqual(["card-follow-ups", "card-leads", "card-active-jobs"]);
  });
});

describe("getting started (AC5)", () => {
  it("offers the three actions to an owner of a new organization", async () => {
    open("owner", { [STARTED]: () => jsonResponse({ show: true }) });
    const card = await screen.findByTestId("card-getting-started");
    expect(within(card).getByRole("link", { name: "Add a lead" })).toHaveAttribute(
      "href",
      "/leads/new",
    );
    expect(within(card).getByRole("link", { name: "Create a project" })).toHaveAttribute(
      "href",
      expect.stringContaining("new=true"),
    );
    expect(within(card).getByRole("link", { name: "Upload plans" })).toBeInTheDocument();
  });

  it("offers only what a Field user may use", async () => {
    open("field", { [STARTED]: () => jsonResponse({ show: true }) });
    const card = await screen.findByTestId("card-getting-started");
    expect(within(card).queryByRole("link", { name: "Add a lead" })).not.toBeInTheDocument();
    expect(within(card).queryByRole("link", { name: "Create a project" })).not.toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Upload plans" })).toBeInTheDocument();
  });

  it("is absent once the organization has data", async () => {
    open("owner");
    await screen.findByTestId("card-leads");
    await waitFor(() => {
      expect(screen.queryByTestId("card-getting-started")).not.toBeInTheDocument();
    });
  });
});

describe("independent loading and failure (AC7)", () => {
  it("shows skeletons while loading", async () => {
    open("owner", { [LEADS]: () => new Promise<Response>(() => undefined) });
    const card = await screen.findByTestId("card-leads");
    expect(within(card).getByRole("status", { name: "Loading Leads" })).toBeInTheDocument();
  });

  it("one failing card shows its error and Retry while the others render", async () => {
    const user = userEvent.setup();
    let fail = true;
    open("owner", {
      [LEADS]: () =>
        fail
          ? errorResponse(500, "internal_error", "Boom")
          : jsonResponse({ new_count: 1, open_count: 1, open_value: "5.00" }),
    });
    const leads = await screen.findByTestId("card-leads");
    expect(await within(leads).findByRole("alert")).toHaveTextContent("Couldn't load leads");
    expect(await screen.findByText("Oak Street kitchen")).toBeInTheDocument();
    expect(await screen.findByText("1 overdue · 2 due today")).toBeInTheDocument();
    fail = false;
    await user.click(within(leads).getByRole("button", { name: "Retry" }));
    expect(await within(leads).findByText("$5.00")).toBeInTheDocument();
  });
});
