import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { COST_CODES, concrete } from "@/features/catalog/cost-codes/testData";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { LINE_1_ID, makeLine } from "../sheet/testData";
import { TEMPLATE, TEMPLATE_ID, makeTemplateSheet } from "./testData";
import type { TemplateSheet } from "./types";

const GET_SHEET = `GET ${TEMPLATE}/sheet`;
const PATCH_LINE = `PATCH /api/v1/estimate-template-lines/${LINE_1_ID}`;

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function open(
  sheet: TemplateSheet,
  role: "owner" | "office" | "project_manager" = "owner",
  extra: Record<string, (request: Request) => Response | Promise<Response>> = {},
) {
  const api = stubApi({
    [GET_SHEET]: () => jsonResponse(sheet),
    [COST_CODES]: () => jsonResponse([concrete]),
    ...extra,
  });
  return { api, ...renderRoute(`/estimates/templates/${TEMPLATE_ID}`, signedInAs(role)) };
}

describe("template editor (S2-010 AC5)", () => {
  it("shows the groups, lines and server totals in the sheet layout, with no status or version", async () => {
    open(makeTemplateSheet());
    expect(
      await screen.findByRole("heading", { level: 1, name: "Kitchen remodel" }),
    ).toBeInTheDocument();
    const demo = within(await screen.findByRole("group", { name: "Line: Remove drywall" }));
    expect(demo.getByText("$57.48")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Demolition" })).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Estimate totals" })).toBeInTheDocument();
    expect(screen.queryByText(/^v\d/)).not.toBeInTheDocument();
    expect(screen.queryByText("Draft")).not.toBeInTheDocument();
  });

  it("saves a line change on the template route with the template's lock_version", async () => {
    let body: Record<string, unknown> = {};
    const updated = makeTemplateSheet(
      { lines: [makeLine({ quantity: "3.000", price: "68.97" })] },
      { lock_version: 6 },
    );
    const { api } = open(makeTemplateSheet(), "owner", {
      [PATCH_LINE]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(updated);
      },
    });
    const demo = within(await screen.findByRole("group", { name: "Line: Remove drywall" }));
    const quantity = demo.getByLabelText("Quantity");
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "3{Enter}");
    await waitFor(() => {
      expect(api.count(PATCH_LINE)).toBe(1);
    });
    expect(body["base_version"]).toBe(5);
    expect(body["quantity"]).toBe("3");
    expect(await screen.findByText("$68.97")).toBeInTheDocument();
  });

  it("a stale save shows the reload toast", async () => {
    const error = vi.spyOn(toast, "error");
    open(makeTemplateSheet(), "owner", {
      [PATCH_LINE]: () => errorResponse(409, "template_stale", "internal"),
    });
    const demo = within(await screen.findByRole("group", { name: "Line: Remove drywall" }));
    const quantity = demo.getByLabelText("Quantity");
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "1{Enter}");
    await waitFor(() => {
      expect(error).toHaveBeenCalledTimes(1);
    });
    expect(error.mock.calls[0]?.[0]).toBe("This template changed, reload to continue");
  });

  it("saves the header name and markup with the template PATCH", async () => {
    let body: Record<string, unknown> = {};
    open(makeTemplateSheet(), "project_manager", {
      [`PATCH ${TEMPLATE}`]: async (request) => {
        body = (await request.clone().json()) as Record<string, unknown>;
        return jsonResponse(makeTemplateSheet({}, { name: "Kitchen v2", lock_version: 6 }));
      },
    });
    const name = await screen.findByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "Kitchen v2");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => {
      expect(body).toEqual({ name: "Kitchen v2", base_version: 5 });
    });
  });

  it("Office opens it read-only: no inputs, no add or archive buttons", async () => {
    open(makeTemplateSheet({}, { editable: false }), "office");
    const demo = within(await screen.findByRole("group", { name: "Line: Remove drywall" }));
    expect(demo.queryByLabelText("Quantity")).not.toBeInTheDocument();
    expect(screen.getByText("You can view this template but not change it.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add group" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save changes" })).not.toBeInTheDocument();
  });

  it("flags a line whose cost code is archived and keeps showing the code (AC4)", async () => {
    open(
      makeTemplateSheet(
        {
          lines: [
            makeLine({
              cost_code: {
                id: concrete.id,
                code: "03",
                name: "Concrete",
                parent_id: null,
                archived: true,
              },
            }),
          ],
        },
        { editable: false },
      ),
      "office",
    );
    const demo = within(await screen.findByRole("group", { name: "Line: Remove drywall" }));
    expect(demo.getByText(/03 Concrete/)).toBeInTheDocument();
    expect(demo.getByText(/Cost code archived/)).toBeInTheDocument();
  });

  it("a missing template shows Template not found", async () => {
    stubApi({ [GET_SHEET]: () => errorResponse(404, "not_found", "nope") });
    renderRoute(`/estimates/templates/${TEMPLATE_ID}`, signedInAs("owner"));
    expect(await screen.findByText("Template not found")).toBeInTheDocument();
  });
});
