import { useState } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { stubApi } from "@/test/api";
import { orgA } from "@/test/orgs";
import { createTestQueryClient, jsonResponse } from "@/test/render";
import { ContactPicker, type ContactPickerValue } from "./ContactPicker";
import { makeContact, page } from "./testData";

vi.mock("@tanstack/react-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@tanstack/react-router")>();
  return { ...actual, useRouteContext: () => ({ orgId: orgA.id }) };
});

const LIST = "GET /api/v1/contacts";

function Harness({ onPick }: { onPick: (value: ContactPickerValue | null) => void }) {
  const [value, setValue] = useState<ContactPickerValue | null>(null);
  return (
    <ContactPicker
      label="Client"
      value={value}
      onChange={(next) => {
        setValue(next);
        onPick(next);
      }}
    />
  );
}

/** The display name of the last existing contact handed to `onChange`. */
function pickedName(onPick: ReturnType<typeof vi.fn>): string | undefined {
  const last = onPick.mock.lastCall?.[0] as ContactPickerValue | null | undefined;
  return last?.kind === "existing" ? last.contact.display_name : undefined;
}

function setup() {
  const onPick = vi.fn();
  render(
    <QueryClientProvider client={createTestQueryClient()}>
      <Harness onPick={onPick} />
    </QueryClientProvider>,
  );
  return onPick;
}

describe("ContactPicker (S1-002 technical approach)", () => {
  it("limits the search text to 100 characters like the API (review A7)", () => {
    stubApi({ [LIST]: () => jsonResponse(page([])) });
    setup();
    expect(screen.getByLabelText("Client")).toHaveAttribute("maxlength", "100");
  });

  it("searches with limit 10, picks by click and can change", async () => {
    const api = stubApi({ [LIST]: () => jsonResponse(page([makeContact()])) });
    const onPick = setup();
    await userEvent.type(screen.getByLabelText("Client"), "dan");
    const option = await screen.findByRole("option", { name: /Dana Homeowner/ });
    const call = api.calls.find((c) => c.key === LIST);
    const params = new URL((call as { request: Request }).request.url).searchParams;
    expect(params.get("q")).toBe("dan");
    expect(params.get("limit")).toBe("10");
    expect(option).toHaveClass("min-h-11");
    await userEvent.click(option);
    expect(pickedName(onPick)).toBe("Dana Homeowner");
    expect(screen.getByText("Dana Homeowner")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Change" }));
    expect(onPick).toHaveBeenLastCalledWith(null);
    expect(screen.getByLabelText("Client")).toBeInTheDocument();
  });

  it("moves with the arrow keys and picks with Enter", async () => {
    stubApi({
      [LIST]: () =>
        jsonResponse(
          page([
            makeContact(),
            makeContact({ id: "0198f0a0-0000-7000-8000-00000000c002", display_name: "Dan Two" }),
          ]),
        ),
    });
    const onPick = setup();
    await userEvent.type(screen.getByLabelText("Client"), "dan");
    await screen.findByRole("option", { name: /Dan Two/ });
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(pickedName(onPick)).toBe("Dan Two");
  });

  it("offers Create '<text>' without calling the create endpoint", async () => {
    const api = stubApi({ [LIST]: () => jsonResponse(page([])) });
    const onPick = setup();
    await userEvent.type(screen.getByLabelText("Client"), "New Person");
    await userEvent.click(await screen.findByRole("option", { name: "Create 'New Person'" }));
    expect(onPick).toHaveBeenLastCalledWith({ kind: "new", name: "New Person" });
    expect(api.count("POST /api/v1/contacts")).toBe(0);
    expect(screen.getByText("New Person (new)")).toBeInTheDocument();
  });
});
