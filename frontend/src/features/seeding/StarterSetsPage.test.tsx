import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { ALL_PACKS, APPLIED, APPLY_REMODELER, PACKS, RESULT, makeApplied } from "./testData";

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function openPage(role: BuilderRole = "owner") {
  const result = renderRoute("/catalog/starter-sets", signedInAs(role));
  await screen.findByRole("heading", { level: 1, name: "Starter sets" });
  return result;
}

function ownerApi(extra: Parameters<typeof stubApi>[0] = {}, applied = [makeApplied()]) {
  return stubApi({
    [`GET ${PACKS}`]: () => jsonResponse(ALL_PACKS),
    [`GET ${APPLIED}`]: () => jsonResponse(applied),
    ...extra,
  });
}

describe("Starter sets page (S2-012 AC1, AC4, AC5, AC8, AC11)", () => {
  it("shows the three packs with description, counts and the loaded badge (AC1, AC4)", async () => {
    ownerApi();
    await openPage();
    const list = await screen.findByRole("list", { name: "Starter sets" });
    const cards = within(list).getAllByRole("listitem");
    expect(cards).toHaveLength(3);
    expect(within(list).getByText("Cost codes and templates for kitchens, baths and additions."));
    expect(within(list).getByText("70 cost codes, 40 items, 1 templates")).toBeInTheDocument();
    expect(within(list).getByText("Loaded: Remodeler, version 1")).toBeInTheDocument();
    expect(within(list).queryByText(/Loaded: Home builder/)).not.toBeInTheDocument();
    const load = within(list).getByRole("button", { name: "Load Home builder" });
    expect(load).toHaveClass("min-h-11");
  });

  it("shows the applied history with who and when (AC4)", async () => {
    ownerApi();
    await openPage();
    const history = await screen.findByRole("region", { name: "Loaded so far" });
    expect(await within(history).findByText("Remodeler, version 1")).toBeInTheDocument();
    expect(within(history).getByText(/by Olivia Owner/)).toBeInTheDocument();
    expect(within(history).getByText(/111 added/)).toBeInTheDocument();
  });

  it("confirm sheet, apply, then the result with added, skipped and reasons (AC1)", async () => {
    const api = ownerApi({ [`POST ${APPLY_REMODELER}`]: () => jsonResponse(RESULT) });
    await openPage();
    await userEvent.click(await screen.findByRole("button", { name: "Load Remodeler" }));
    const sheet = await screen.findByRole("dialog");
    expect(within(sheet).getByText("Existing items are never changed.")).toBeInTheDocument();
    expect(within(sheet).getByText("70 cost codes")).toBeInTheDocument();
    await userEvent.click(within(sheet).getByRole("button", { name: "Load starter set" }));
    expect(await within(sheet).findByText("Remodeler loaded")).toBeInTheDocument();
    expect(within(sheet).getByText("65 added, 5 skipped")).toBeInTheDocument();
    expect(within(sheet).getByText("38 added, 2 skipped")).toBeInTheDocument();
    expect(within(sheet).getByText("0 added, 1 skipped")).toBeInTheDocument();
    expect(
      within(sheet).getByText("It is archived in your catalog, so it was not restored."),
    ).toBeInTheDocument();
    expect(
      within(sheet).getByText("You already have it, so it was left as it is."),
    ).toBeInTheDocument();
    expect(within(sheet).getByText("Another template already uses this name.")).toBeInTheDocument();
    expect(
      within(sheet).getByText("The template was added, but a line has no cost code."),
    ).toBeInTheDocument();
    expect(api.count(`POST ${APPLY_REMODELER}`)).toBe(1);
  });

  it("refreshes cost codes, items, templates and the history after applying", async () => {
    let appliedCalls = 0;
    const api = ownerApi({
      [`GET ${APPLIED}`]: () => {
        appliedCalls += 1;
        return jsonResponse([makeApplied()]);
      },
      [`POST ${APPLY_REMODELER}`]: () => jsonResponse(RESULT),
    });
    await openPage();
    await screen.findByRole("list", { name: "Starter sets" });
    await waitFor(() => {
      expect(appliedCalls).toBe(1);
    });
    await userEvent.click(screen.getByRole("button", { name: "Load Remodeler" }));
    await userEvent.click(await screen.findByRole("button", { name: "Load starter set" }));
    await screen.findByText("Remodeler loaded");
    await waitFor(() => {
      expect(appliedCalls).toBe(2);
    });
    expect(api.count(`POST ${APPLY_REMODELER}`)).toBe(1);
  });

  it("disables the button with a progress state while running, so it cannot apply twice (AC8)", async () => {
    let release: (() => void) | undefined;
    const api = ownerApi({
      [`POST ${APPLY_REMODELER}`]: () =>
        new Promise<Response>((resolve) => {
          release = () => {
            resolve(jsonResponse(RESULT));
          };
        }),
    });
    await openPage();
    await userEvent.click(await screen.findByRole("button", { name: "Load Remodeler" }));
    const sheet = await screen.findByRole("dialog");
    await userEvent.click(within(sheet).getByRole("button", { name: "Load starter set" }));
    const busy = await within(sheet).findByRole("button", { name: "Loading starter set..." });
    expect(busy).toBeDisabled();
    await userEvent.click(busy);
    expect(within(sheet).getByRole("button", { name: "Cancel" })).toBeDisabled();
    await waitFor(() => {
      expect(release).toBeDefined();
    });
    release?.();
    expect(await within(sheet).findByText("Remodeler loaded")).toBeInTheDocument();
    expect(api.count(`POST ${APPLY_REMODELER}`)).toBe(1);
  });

  it("shows a plain error and lets the owner retry when applying fails (AC2)", async () => {
    let fail = true;
    ownerApi({
      [`POST ${APPLY_REMODELER}`]: () =>
        fail
          ? errorResponse(503, "service_unavailable", "psycopg exploded: relation x")
          : jsonResponse(RESULT),
    });
    await openPage();
    await userEvent.click(await screen.findByRole("button", { name: "Load Remodeler" }));
    const sheet = await screen.findByRole("dialog");
    await userEvent.click(within(sheet).getByRole("button", { name: "Load starter set" }));
    expect(
      await within(sheet).findByText("Couldn't load the starter set. Nothing was changed."),
    ).toBeInTheDocument();
    expect(within(sheet).queryByText(/psycopg/)).not.toBeInTheDocument();
    expect(within(sheet).queryByText(/loaded$/)).not.toBeInTheDocument();
    fail = false;
    await userEvent.click(within(sheet).getByRole("button", { name: "Load starter set" }));
    expect(await within(sheet).findByText("Remodeler loaded")).toBeInTheDocument();
  });

  it("shows an error with a retry when the packs fail to load", async () => {
    let fail = true;
    stubApi({
      [`GET ${PACKS}`]: () =>
        fail ? errorResponse(500, "server_error", "boom") : jsonResponse(ALL_PACKS),
      [`GET ${APPLIED}`]: () => jsonResponse([]),
    });
    await openPage();
    expect(await screen.findByText("We couldn't load the starter sets.")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("list", { name: "Starter sets" })).toBeInTheDocument();
    expect(await screen.findByText("Nothing has been loaded yet.")).toBeInTheDocument();
  });

  it.each(["project_manager", "office"] as const)(
    "%s sees the explanation and makes no starter-pack calls (AC5)",
    async (role) => {
      const api = stubApi({});
      await openPage(role);
      expect(screen.getByText("Ask the owner to load the starter set.")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /^Load/ })).not.toBeInTheDocument();
      expect(api.calls.filter((c) => c.key.includes("starter-packs"))).toHaveLength(0);
    },
  );
});

describe("Starter sets page, review fixes (S2-012)", () => {
  it("shows the catalog sub-navigation with 44 px tabs that scroll on their own", async () => {
    ownerApi();
    await openPage();
    const nav = screen.getByRole("navigation", { name: "Catalog sections" });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Cost codes", "Items", "Starter sets"]);
    expect(within(nav).getAllByRole("link")[0]).toHaveClass("min-h-11");
    expect(within(nav).getByRole("list")).toHaveClass("overflow-x-auto");
  });

  it("cannot be dismissed while the load is running", async () => {
    let release: (() => void) | undefined;
    ownerApi({
      [`POST ${APPLY_REMODELER}`]: () =>
        new Promise<Response>((resolve) => {
          release = () => {
            resolve(jsonResponse(RESULT));
          };
        }),
    });
    await openPage();
    await userEvent.click(await screen.findByRole("button", { name: "Load Remodeler" }));
    const sheet = await screen.findByRole("dialog");
    await userEvent.click(within(sheet).getByRole("button", { name: "Load starter set" }));
    await within(sheet).findByRole("button", { name: "Loading starter set..." });
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await waitFor(() => {
      expect(release).toBeDefined();
    });
    release?.();
    expect(await within(sheet).findByText("Remodeler loaded")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });
});
