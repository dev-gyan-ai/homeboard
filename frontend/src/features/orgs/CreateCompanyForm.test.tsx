import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { currentOrg, meWith, membership } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { stubBrowserTimeZone } from "@/test/timezone";
import { ACTIVE_ORG_KEY } from "./activeOrg";
import { codePointLength, createCompanySchema } from "./schemas";

const newOrg = { id: "0198f0a0-0000-7000-8000-0000000000cc", name: "Cedar & Sons" };
const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function renderOnboarding() {
  return renderRoute("/onboarding/company", { me: meWith([]), currentOrgs: "fetch" });
}

async function submitName(user: ReturnType<typeof userEvent.setup>, name: string) {
  const input = await screen.findByLabelText("Company name");
  await user.clear(input);
  if (name) await user.type(input, name);
  await user.click(screen.getByRole("button", { name: "Create company" }));
}

describe("CreateCompanyForm (AC1)", () => {
  it("asks for the company name only: no trade, logo, markup or tax fields", async () => {
    renderOnboarding();
    const form = (await screen.findByRole("button", { name: "Create company" })).closest("form");
    expect(form).not.toBeNull();
    const inputs = form?.querySelectorAll("input, select, textarea") ?? [];
    expect(inputs).toHaveLength(1);
    expect(within(form as HTMLFormElement).getByLabelText("Company name")).toBe(inputs[0]);
    for (const label of [/trade/i, /logo/i, /markup/i, /tax/i]) {
      expect(screen.queryByLabelText(label)).not.toBeInTheDocument();
    }
  });

  it("creates the organization, then shows the dashboard with its name", async () => {
    stubBrowserTimeZone({ zone: "America/Chicago" });
    let created = false;
    const stub = stubApi({
      "POST /api/v1/organizations": () => {
        created = true;
        return jsonResponse({ ...newOrg, role: "owner" }, 201);
      },
      "GET /api/v1/auth/me": () =>
        jsonResponse(created ? meWith([membership(newOrg)], newOrg.id) : meWith([])),
      "GET /api/v1/organizations/current": () => jsonResponse(currentOrg(newOrg)),
      "GET /api/health": health,
    });
    const user = userEvent.setup();
    const { router } = renderOnboarding();
    await submitName(user, "  Cedar & Sons  ");

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
    const header = within(screen.getByRole("banner"));
    expect(header.getByText("Cedar & Sons")).toBeInTheDocument();
    expect(header.getByText("Owner")).toBeInTheDocument();

    const post = stub.calls.find((c) => c.key === "POST /api/v1/organizations");
    expect(await post?.request.clone().json()).toEqual({
      name: "Cedar & Sons",
      timezone: "America/Chicago",
    });
    expect(localStorage.getItem(ACTIVE_ORG_KEY)).toBe(newOrg.id);
    const current = stub.calls.find((c) => c.key === "GET /api/v1/organizations/current");
    expect(current?.request.headers.get("X-Organization-Id")).toBe(newOrg.id);
  });
});

describe("CreateCompanyForm browser time zone (S1-001 AC10)", () => {
  async function createAndReadBody(): Promise<unknown> {
    let created = false;
    const stub = stubApi({
      "POST /api/v1/organizations": () => {
        created = true;
        return jsonResponse({ ...newOrg, role: "owner" }, 201);
      },
      "GET /api/v1/auth/me": () =>
        jsonResponse(created ? meWith([membership(newOrg)], newOrg.id) : meWith([])),
      "GET /api/v1/organizations/current": () => jsonResponse(currentOrg(newOrg)),
      "GET /api/health": health,
    });
    const user = userEvent.setup();
    renderOnboarding();
    await submitName(user, "Cedar & Sons");
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    const post = stub.calls.find((c) => c.key === "POST /api/v1/organizations");
    return post?.request.clone().json();
  }

  it("sends the browser's IANA zone with the name", async () => {
    stubBrowserTimeZone({ zone: "Europe/Berlin" });
    expect(await createAndReadBody()).toEqual({ name: "Cedar & Sons", timezone: "Europe/Berlin" });
  });

  it("omits the zone when the browser reports none, and creation still succeeds", async () => {
    stubBrowserTimeZone({ zone: undefined });
    expect(await createAndReadBody()).toEqual({ name: "Cedar & Sons" });
  });

  it("omits the zone when reading it throws, and creation still succeeds", async () => {
    stubBrowserTimeZone({ fails: true });
    expect(await createAndReadBody()).toEqual({ name: "Cedar & Sons" });
  });
});

describe("CreateCompanyForm validation (AC2)", () => {
  it("shows an inline error for an empty or blank name and does not submit", async () => {
    const stub = stubApi({});
    const user = userEvent.setup();
    renderOnboarding();
    await submitName(user, "   ");
    const input = screen.getByLabelText("Company name");
    expect(await screen.findByText("Company name is required.")).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input.getAttribute("aria-describedby")).toBe("company-name-error");
    expect(stub.count("POST /api/v1/organizations")).toBe(0);
  });

  it("shows an inline error over 120 characters", async () => {
    const stub = stubApi({});
    const user = userEvent.setup();
    renderOnboarding();
    const input = await screen.findByLabelText("Company name");
    await user.click(input);
    await user.paste("a".repeat(121));
    await user.click(screen.getByRole("button", { name: "Create company" }));
    expect(
      await screen.findByText("Company name must be 120 characters or fewer."),
    ).toBeInTheDocument();
    expect(stub.count("POST /api/v1/organizations")).toBe(0);
  });

  it("counts characters like the server (code points) and rejects control characters", () => {
    const emoji = "🏠".repeat(120);
    expect(emoji.length).toBe(240);
    expect(codePointLength(emoji)).toBe(120);
    expect(createCompanySchema.safeParse({ name: emoji }).success).toBe(true);
    expect(createCompanySchema.safeParse({ name: "a".repeat(120) }).success).toBe(true);
    expect(createCompanySchema.safeParse({ name: "a".repeat(121) }).success).toBe(false);
    const nul = createCompanySchema.safeParse({ name: "Acme\u0000Co" });
    expect(nul.error?.issues[0]?.message).toBe("Company name can't contain control characters.");
    expect(createCompanySchema.safeParse({ name: "Ac\uD800me" }).success).toBe(false);
  });

  it("maps a server 422 on body.name to plain wording by code, never the raw text", async () => {
    stubApi({
      "POST /api/v1/organizations": () =>
        errorResponse(422, "validation_error", "Validation failed", {
          details: [
            {
              field: "body.name",
              message: "Value error, raw validator text",
              code: "org_name_too_long",
            },
          ],
        }),
    });
    const user = userEvent.setup();
    renderOnboarding();
    await submitName(user, "Acme");
    expect(
      await screen.findByText("Company name must be 120 characters or fewer."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/raw validator text/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Company name")).toHaveFocus();
  });
});

describe("CreateCompanyForm states (AC10)", () => {
  it("shows the loading state while creating", async () => {
    let release: (r: Response) => void = () => undefined;
    stubApi({
      "POST /api/v1/organizations": () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    });
    const user = userEvent.setup();
    renderOnboarding();
    await submitName(user, "Acme");
    expect(await screen.findByRole("button", { name: "Creating…" })).toBeDisabled();
    release(errorResponse(500, "internal_error", "boom"));
    expect(await screen.findByRole("button", { name: "Create company" })).toBeEnabled();
  });

  it("shows a friendly error and stays on the form when creation fails", async () => {
    stubApi({
      "POST /api/v1/organizations": () => errorResponse(500, "internal_error", "Traceback…"),
    });
    const user = userEvent.setup();
    const { router } = renderOnboarding();
    await submitName(user, "Acme");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn't create your company. Please try again.",
    );
    expect(screen.queryByText(/Traceback/)).not.toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/onboarding/company");
    expect(localStorage.getItem(ACTIVE_ORG_KEY)).toBeNull();
  });

  it("treats an empty-body error response as a failure", async () => {
    stubApi({ "POST /api/v1/organizations": () => new Response(null, { status: 502 }) });
    const user = userEvent.setup();
    const { router } = renderOnboarding();
    await submitName(user, "Acme");
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't create your company.");
    expect(router.state.location.pathname).toBe("/onboarding/company");
  });

  it("shows the wait time on 429", async () => {
    stubApi({
      "POST /api/v1/organizations": () =>
        errorResponse(429, "rate_limited", "Slow down", { headers: { "Retry-After": "120" } }),
    });
    const user = userEvent.setup();
    renderOnboarding();
    await submitName(user, "Acme");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts. Try again in 2 minutes.",
    );
  });

  it("offers sign-out in the account layout", async () => {
    renderOnboarding();
    expect(await screen.findByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });
});
