import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, stubApi } from "@/test/api";
import { currentOrg, orgA, signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { orgKeys } from "./queries";
import { filterTimeZones, supportedTimeZones, timeZoneLabel } from "./timezones";

const PUT_ZONE = "PUT /api/v1/organizations/current/timezone";
const PATH = "/settings/company";

let toastSuccess: ReturnType<typeof vi.spyOn>;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
  // sonner keeps toasts between tests, so failures are checked on the call, not the DOM.
  toastSuccess = vi.spyOn(toast, "success");
});

function ownerAt(zone = "America/Chicago") {
  return signedInAs("owner", zone);
}

async function zoneSelect() {
  return screen.findByRole("combobox", { name: "Time zone" });
}

function optionValues(select: HTMLElement): string[] {
  return within(select)
    .getAllByRole("option")
    .map((option) => (option as HTMLOptionElement).value);
}

describe("Company settings: Owner changes the time zone (S1-001 AC11)", () => {
  it("shows the current zone selected and Save disabled until it changes", async () => {
    stubApi({});
    renderRoute(PATH, ownerAt("America/Chicago"));
    expect(await screen.findByRole("heading", { level: 1, name: "Company" })).toBeInTheDocument();
    const select = await zoneSelect();
    expect(select).toHaveValue("America/Chicago");
    expect(select).toHaveClass("h-11");
    expect(screen.getByRole("button", { name: "Save time zone" })).toBeDisabled();
    expect(screen.getByLabelText("Search time zones")).toBeInTheDocument();
  });

  it("lists the browser's IANA zones", async () => {
    stubApi({});
    renderRoute(PATH, ownerAt());
    const values = optionValues(await zoneSelect());
    expect(values).toEqual(expect.arrayContaining(["America/Denver", "Europe/London", "UTC"]));
    expect(values.length).toBeGreaterThan(300);
  });

  it("filters the list by search, keeping the current choice", async () => {
    stubApi({});
    const user = userEvent.setup();
    renderRoute(PATH, ownerAt("America/Chicago"));
    const select = await zoneSelect();
    await user.type(screen.getByLabelText("Search time zones"), "los angeles");
    expect(optionValues(select)).toEqual(["America/Chicago", "America/Los_Angeles"]);
    expect(select).toHaveValue("America/Chicago");
    expect(screen.getByText("1 time zone matches.")).toBeInTheDocument();

    await user.clear(screen.getByLabelText("Search time zones"));
    await user.type(screen.getByLabelText("Search time zones"), "zzzz-nowhere");
    expect(screen.getByText("No time zones match your search.")).toBeInTheDocument();
    expect(optionValues(select)).toEqual(["America/Chicago"]);
  });

  it("saves the new zone, confirms it and shows it as current", async () => {
    const stub = stubApi({
      [PUT_ZONE]: () =>
        jsonResponse({
          ...currentOrg(orgA, "owner", ["app.access", "org.manage"]),
          timezone: "America/Denver",
        }),
    });
    const user = userEvent.setup();
    const { queryClient } = renderRoute(PATH, ownerAt("America/Chicago"));
    const select = await zoneSelect();
    await user.type(screen.getByLabelText("Search time zones"), "denver");
    await user.selectOptions(select, "America/Denver");
    await user.click(screen.getByRole("button", { name: "Save time zone" }));

    expect(await screen.findByText("Time zone saved.")).toBeInTheDocument();
    expect(toastSuccess).toHaveBeenCalledTimes(1);
    const put = stub.calls.find((c) => c.key === PUT_ZONE);
    expect(await put?.request.clone().json()).toEqual({ timezone: "America/Denver" });
    expect(put?.request.headers.get("X-Organization-Id")).toBe(orgA.id);
    expect(put?.request.headers.get("X-CSRF-Token")).toBe("tok");
    expect(queryClient.getQueryData<{ timezone: string }>(orgKeys.current(orgA.id))?.timezone).toBe(
      "America/Denver",
    );
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Save time zone" })).toBeDisabled();
    });
    expect(select).toHaveValue("America/Denver");
  });

  it("shows a 422 timezone_invalid as a plain field error, never the raw text", async () => {
    stubApi({
      [PUT_ZONE]: () =>
        errorResponse(422, "validation_error", "Validation failed", {
          details: [
            {
              field: "body.timezone",
              message: "Value error, raw zoneinfo text",
              code: "timezone_invalid",
            },
          ],
        }),
    });
    const user = userEvent.setup();
    renderRoute(PATH, ownerAt("America/Chicago"));
    const select = await zoneSelect();
    await user.selectOptions(select, "Europe/London");
    await user.click(screen.getByRole("button", { name: "Save time zone" }));

    expect(await screen.findByText("Choose a time zone from the list.")).toBeInTheDocument();
    expect(screen.queryByText(/raw zoneinfo text/)).not.toBeInTheDocument();
    expect(select).toHaveAttribute("aria-invalid", "true");
    expect(select.getAttribute("aria-describedby")).toBeTruthy();
    expect(select).toHaveFocus();
    expect(toastSuccess).not.toHaveBeenCalled();
  });

  it("explains a 403 without claiming success", async () => {
    stubApi({ [PUT_ZONE]: () => errorResponse(403, "permission_denied", "Forbidden") });
    const user = userEvent.setup();
    renderRoute(PATH, ownerAt("America/Chicago"));
    await user.selectOptions(await zoneSelect(), "Europe/London");
    await user.click(screen.getByRole("button", { name: "Save time zone" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Only the company owner can change the time zone.",
    );
    expect(toastSuccess).not.toHaveBeenCalled();
  });

  it.each([
    ["a 500", () => errorResponse(500, "internal_error", "Traceback: boom")],
    ["an empty-body 502", () => new Response(null, { status: 502 })],
  ])("treats %s as a failure", async (_label, respond) => {
    stubApi({ [PUT_ZONE]: respond });
    const user = userEvent.setup();
    renderRoute(PATH, ownerAt("America/Chicago"));
    const select = await zoneSelect();
    await user.selectOptions(select, "Europe/London");
    await user.click(screen.getByRole("button", { name: "Save time zone" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We couldn't save the time zone. Please try again.",
    );
    expect(screen.queryByText(/Traceback/)).not.toBeInTheDocument();
    expect(toastSuccess).not.toHaveBeenCalled();
    expect(select).toHaveValue("Europe/London");
  });

  it("shows the wait time on 429", async () => {
    stubApi({
      [PUT_ZONE]: () =>
        errorResponse(429, "rate_limited", "Slow down", { headers: { "Retry-After": "60" } }),
    });
    const user = userEvent.setup();
    renderRoute(PATH, ownerAt("America/Chicago"));
    await user.selectOptions(await zoneSelect(), "Europe/London");
    await user.click(screen.getByRole("button", { name: "Save time zone" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts. Try again in 1 minute.",
    );
  });

  it("keeps a stored zone this browser doesn't list selectable", async () => {
    stubApi({});
    renderRoute(PATH, ownerAt("US/Eastern"));
    const select = await zoneSelect();
    expect(select).toHaveValue("US/Eastern");
  });
});

describe("Company settings: other roles read the zone only (S1-001 AC11)", () => {
  it.each(["project_manager", "office", "field"] satisfies BuilderRole[])(
    "%s sees the zone but no way to change it",
    async (role) => {
      const stub = stubApi({});
      renderRoute(PATH, signedInAs(role, "America/Phoenix"));
      expect(await screen.findByText("America / Phoenix")).toBeInTheDocument();
      expect(screen.getByText("Only the company owner can change this.")).toBeInTheDocument();
      expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Save time zone" })).not.toBeInTheDocument();
      expect(stub.count(PUT_ZONE)).toBe(0);
    },
  );
});

describe("time zone helpers", () => {
  it("lists sorted unique zones including UTC and the default", () => {
    const zones = supportedTimeZones();
    expect(zones).toContain("UTC");
    expect(zones).toContain("America/New_York");
    expect(new Set(zones).size).toBe(zones.length);
    expect([...zones].sort((a, b) => a.localeCompare(b, "en"))).toEqual(zones);
  });

  it("matches every word, ignoring case, spaces, underscores and slashes", () => {
    const zones = ["America/Los_Angeles", "America/New_York", "Europe/London"];
    expect(filterTimeZones(zones, "  LOS  angeles ")).toEqual(["America/Los_Angeles"]);
    expect(filterTimeZones(zones, "america york")).toEqual(["America/New_York"]);
    expect(filterTimeZones(zones, "america/new_york")).toEqual(["America/New_York"]);
    expect(filterTimeZones(zones, "")).toEqual(zones);
    expect(timeZoneLabel("America/Argentina/Buenos_Aires")).toBe(
      "America / Argentina / Buenos Aires",
    );
  });
});
