import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { COST_CODES } from "@/features/catalog/cost-codes/testData";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ESTIMATE_ID, makeEstimate } from "../header/testData";
import { makeSheet } from "../sheet/testData";
import { makeTemplate } from "./testData";

const SAVE = "POST /api/v1/estimate-templates/from-estimate";

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function open(
  role: "owner" | "office" | "project_manager",
  status: "draft" | "accepted" = "draft",
  save: () => Response = () => jsonResponse(makeTemplate(), 201),
) {
  const estimate = makeEstimate({ status, editable: status === "draft" });
  const api = stubApi({
    [`GET /api/v1/estimates/${ESTIMATE_ID}`]: () => jsonResponse(estimate),
    [`GET /api/v1/estimates/${ESTIMATE_ID}/sheet`]: () => jsonResponse(makeSheet({}, estimate)),
    [COST_CODES]: () => jsonResponse([]),
    [SAVE]: save,
  });
  renderRoute(`/estimates/${ESTIMATE_ID}`, signedInAs(role));
  return api;
}

describe("Save as template (S2-010 AC1, AC10)", () => {
  it("opens a single-column dialog with the estimate's name and posts name and description", async () => {
    const api = open("project_manager");
    await userEvent.click(await screen.findByRole("button", { name: "Save as template" }));
    const name = await screen.findByLabelText("Template name");
    expect(name).toHaveValue("Kitchen");
    await userEvent.clear(name);
    await userEvent.type(name, "Kitchen base");
    await userEvent.type(screen.getByLabelText("Description (optional)"), "Standard kitchen");
    await userEvent.click(screen.getByRole("button", { name: "Save template" }));
    await waitFor(() => {
      expect(api.count(SAVE)).toBe(1);
    });
    const call = api.calls.find((c) => c.key === SAVE);
    expect(await call?.request.clone().json()).toEqual({
      estimate_id: ESTIMATE_ID,
      name: "Kitchen base",
      description: "Standard kitchen",
    });
    await waitFor(() => {
      expect(screen.queryByLabelText("Template name")).not.toBeInTheDocument();
    });
  });

  it("is offered on an Accepted estimate too", async () => {
    open("owner", "accepted");
    expect(await screen.findByRole("button", { name: "Save as template" })).toBeInTheDocument();
  });

  it("is hidden for Office", async () => {
    open("office");
    await screen.findByRole("heading", { level: 1, name: "Kitchen" });
    expect(screen.queryByRole("button", { name: "Save as template" })).not.toBeInTheDocument();
  });

  it("requires a name and limits the description to 500 characters", async () => {
    const api = open("owner");
    await userEvent.click(await screen.findByRole("button", { name: "Save as template" }));
    await userEvent.clear(await screen.findByLabelText("Template name"));
    await userEvent.click(screen.getByRole("button", { name: "Save template" }));
    expect(await screen.findByText("Enter a name for this template")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Template name"), "X");
    await userEvent.click(screen.getByLabelText("Description (optional)"));
    await userEvent.paste("a".repeat(501));
    await userEvent.click(screen.getByRole("button", { name: "Save template" }));
    expect(await screen.findByText("Use at most 500 characters")).toBeInTheDocument();
    expect(api.count(SAVE)).toBe(0);
  });

  it("shows a taken name on the name field in plain words (AC11)", async () => {
    open("owner", "draft", () =>
      errorResponse(422, "template_name_taken", "internal text", {
        details: [{ field: "body.name", message: "internal text", code: "template_name_taken" }],
      }),
    );
    await userEvent.click(await screen.findByRole("button", { name: "Save as template" }));
    await userEvent.click(await screen.findByRole("button", { name: "Save template" }));
    expect(
      await screen.findByText("A template with this name already exists."),
    ).toBeInTheDocument();
    expect(screen.queryByText("internal text")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Template name")).toHaveAttribute("aria-invalid", "true");
  });
});
