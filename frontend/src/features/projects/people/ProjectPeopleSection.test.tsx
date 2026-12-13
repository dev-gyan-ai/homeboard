import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { makeContact, page } from "@/features/contacts/testData";
import { errorResponse, stubApi, type Handler } from "@/test/api";
import { signedInAs, type BuilderRole } from "@/test/orgs";
import { makeOverview, makeProject, projectId } from "@/test/projects";
import { jsonResponse, renderRoute, testMe } from "@/test/render";
import type { ProjectPeople } from "./api";

const GET = `GET /api/v1/projects/${projectId}`;
const LIST = "GET /api/v1/projects";
const PEOPLE = `GET /api/v1/projects/${projectId}/people`;
const ADD_TEAM = `POST /api/v1/projects/${projectId}/team`;
const ADD_CLIENT = `POST /api/v1/projects/${projectId}/clients`;
const MEMBERS = "GET /api/v1/organizations/current/members";
const CONTACTS = "GET /api/v1/contacts";
const CREATE_CONTACT = "POST /api/v1/contacts";

const me = testMe.user.id;
const fran = "0198f0a0-0000-7000-8000-000000000002";
const oscar = "0198f0a0-0000-7000-8000-000000000003";
const pat = "0198f0a0-0000-7000-8000-000000000004";
const dana = makeContact();
const hana = makeContact({
  id: "0198f0a0-0000-7000-8000-00000000c002",
  name: "Hana Client",
  display_name: "Hana Client",
  email: "hana@example.com",
});

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

beforeEach(() => {
  vi.mocked(toast.success).mockClear();
  vi.mocked(toast.error).mockClear();
  document.cookie = "csrf_token=test-csrf; path=/";
});

const onlyMe: ProjectPeople = {
  team: [{ user_id: me, name: "Ada Builder", role: "owner", is_former_member: false }],
  clients: [],
};

const full: ProjectPeople = {
  team: [
    { user_id: me, name: "Ada Builder", role: "owner", is_former_member: false },
    { user_id: fran, name: "Fran Field", role: "field", is_former_member: false },
    { user_id: pat, name: "Pat Gone", role: null, is_former_member: true },
  ],
  clients: [
    {
      contact_id: dana.id,
      display_name: "Dana Homeowner",
      company: "Dana LLC",
      email: "dana@example.com",
      phone: "(555) 010-2000",
      is_archived: false,
    },
    {
      contact_id: hana.id,
      display_name: "Old Client",
      company: null,
      email: null,
      phone: null,
      is_archived: true,
    },
  ],
};

const members = [
  { id: "m1", user_id: me, name: "Ada Builder", role: "owner" },
  { id: "m2", user_id: fran, name: "Fran Field", role: "field" },
  { id: "m3", user_id: oscar, name: "Oscar Office", role: "office" },
  { id: "m4", user_id: pat, name: "Pat Manager", role: "project_manager" },
];

/** The server's current people: GET returns it, and a successful write replaces it. */
let current: ProjectPeople = { team: [], clients: [] };

/** A write handler answering `next` and storing it as the server state. */
function writes(next: ProjectPeople): Handler {
  return () => {
    current = next;
    return jsonResponse(next);
  };
}

function open(role: BuilderRole, people: ProjectPeople, extra: Record<string, Handler> = {}) {
  current = people;
  const stub = stubApi({
    [GET]: () => jsonResponse(makeProject()),
    [LIST]: () => jsonResponse({ items: [], next_cursor: null }),
    [PEOPLE]: () => jsonResponse(current),
    [`${GET}/overview`]: () => jsonResponse(makeOverview(makeProject())),
    [MEMBERS]: () => jsonResponse(members),
    ...extra,
  });
  const view = renderRoute(`/projects/${projectId}`, signedInAs(role));
  return { stub, ...view };
}

async function teamSection() {
  const heading = await screen.findByRole("heading", { level: 3, name: "Team" });
  const section = heading.closest("section");
  if (!section) throw new Error("no team section");
  return within(section);
}

async function clientsSection() {
  const heading = await screen.findByRole("heading", { level: 3, name: "Clients" });
  const section = heading.closest("section");
  if (!section) throw new Error("no clients section");
  return within(section);
}

async function bodyOf(stub: ReturnType<typeof stubApi>, key: string): Promise<unknown> {
  const call = stub.calls.find((c) => c.key === key);
  if (!call) throw new Error(`no ${key} call`);
  return call.request.clone().json();
}

describe("people section (AC1, AC2, AC6, AC7, AC9)", () => {
  it("lists team names with roles and a former member tag, and clients with contact links", async () => {
    open("owner", full);
    const team = await teamSection();
    expect(team.getByText("Fran Field")).toBeInTheDocument();
    expect(team.getByText("Field")).toBeInTheDocument();
    expect(team.getByText("Owner")).toBeInTheDocument();
    expect(team.getByText("Former member")).toBeInTheDocument();
    const clients = await clientsSection();
    expect(clients.getByText("Dana Homeowner")).toBeInTheDocument();
    expect(clients.getByText("Dana LLC")).toBeInTheDocument();
    expect(clients.getByRole("link", { name: "(555) 010-2000" })).toHaveAttribute(
      "href",
      "tel:5550102000",
    );
    expect(clients.getByRole("link", { name: "dana@example.com" })).toBeInTheDocument();
    // An archived contact still shows its name (AC9).
    expect(clients.getByText("Old Client")).toBeInTheDocument();
    expect(clients.getByText("Archived")).toBeInTheDocument();
  });

  it.each(["field", "office"] as const)(
    "%s users see the people but no add or remove buttons",
    async (role) => {
      open(role, full);
      const team = await teamSection();
      expect(team.getByText("Fran Field")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Add teammates/ })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Add clients/ })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /^Remove/ })).not.toBeInTheDocument();
    },
  );

  it("shows the empty states with prompts to add people (AC11)", async () => {
    open("project_manager", onlyMe);
    const team = await teamSection();
    expect(team.getByText("Only you are on this project")).toBeInTheDocument();
    expect(team.getByRole("button", { name: "Add teammates" })).toBeInTheDocument();
    const clients = await clientsSection();
    expect(clients.getByText("No clients yet")).toBeInTheDocument();
    expect(clients.getByRole("button", { name: "Add clients" })).toBeInTheDocument();
  });

  it("shows an error when the people can't be loaded", async () => {
    open("owner", onlyMe, { [PEOPLE]: () => errorResponse(500, "internal", "boom") });
    expect(
      await screen.findByText("We couldn't load the people on this project."),
    ).toBeInTheDocument();
  });

  it("removes a teammate and shows the server's last-manager rule as a toast (AC4)", async () => {
    const remove = vi.fn(() =>
      errorResponse(422, "last_project_manager", "raw server text", {
        details: [],
      }),
    );
    const { stub } = open("owner", full, {
      [`DELETE /api/v1/projects/${projectId}/team/${me}`]: remove,
      [`DELETE /api/v1/projects/${projectId}/team/${fran}`]: writes({
        ...full,
        team: full.team.filter((m) => m.user_id !== fran),
      }),
    });
    const user = userEvent.setup();
    const team = await teamSection();
    await user.click(team.getByRole("button", { name: "Remove Ada Builder from the team" }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith(
        "Add another Owner or Project Manager to this project before removing this person.",
      );
    });
    await user.click(team.getByRole("button", { name: "Remove Fran Field from the team" }));
    await waitFor(() => {
      expect(team.queryByText("Fran Field")).not.toBeInTheDocument();
    });
    expect(toast.success).toHaveBeenCalledWith("Fran Field was removed from the team.");
    expect(stub.count(`DELETE /api/v1/projects/${projectId}/team/${fran}`)).toBe(1);
  });

  it("removes a client", async () => {
    const key = `DELETE /api/v1/projects/${projectId}/clients/${dana.id}`;
    const { stub } = open("owner", full, {
      [key]: writes({ ...full, clients: full.clients.filter((c) => c.contact_id !== dana.id) }),
    });
    const user = userEvent.setup();
    const clients = await clientsSection();
    await user.click(
      clients.getByRole("button", { name: "Remove Dana Homeowner from the clients" }),
    );
    await waitFor(() => {
      expect(clients.queryByText("Dana Homeowner")).not.toBeInTheDocument();
    });
    expect(stub.count(key)).toBe(1);
  });
});

describe("team picker (AC1, AC10)", () => {
  it("searches, keeps people already on the project checked, and adds the picked ones in one request", async () => {
    const { stub } = open("owner", onlyMe, {
      [ADD_TEAM]: writes({
        ...onlyMe,
        team: [
          ...onlyMe.team,
          { user_id: oscar, name: "Oscar Office", role: "office", is_former_member: false },
          { user_id: fran, name: "Fran Field", role: "field", is_former_member: false },
        ],
      }),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add teammates" }));
    const dialog = await screen.findByRole("dialog", { name: "Add teammates" });
    // Full screen below md (375 px), with a sticky Done button (AC10).
    expect(dialog).toHaveClass("w-full");
    expect(within(dialog).getByRole("button", { name: "Done" }).parentElement).toHaveClass(
      "sticky",
    );
    const sheet = within(dialog);
    const ada = await sheet.findByRole("checkbox", { name: /Ada Builder/ });
    expect(ada).toHaveAttribute("aria-checked", "true");
    expect(ada).toHaveAttribute("aria-disabled", "true");
    expect(ada).toHaveClass("min-h-11"); // 44 px rows

    await user.type(sheet.getByLabelText("Search teammates"), "osc");
    expect(sheet.queryByRole("checkbox", { name: /Fran Field/ })).not.toBeInTheDocument();
    await user.click(sheet.getByRole("checkbox", { name: /Oscar Office/ }));
    await user.clear(sheet.getByLabelText("Search teammates"));
    await user.click(sheet.getByRole("checkbox", { name: /Fran Field/ }));
    expect(sheet.getByRole("checkbox", { name: /Fran Field/ })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    await user.click(sheet.getByRole("button", { name: "Done (add 2)" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(stub.count(ADD_TEAM)).toBe(1);
    expect(await bodyOf(stub, ADD_TEAM)).toEqual({ user_ids: [oscar, fran] });
    const team = await teamSection();
    expect(await team.findByText("Oscar Office")).toBeInTheDocument();
  });

  it("closes without a request when nobody was picked", async () => {
    const { stub } = open("owner", onlyMe);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add teammates" }));
    const sheet = within(await screen.findByRole("dialog", { name: "Add teammates" }));
    await sheet.findByRole("checkbox", { name: /Fran Field/ });
    await user.click(sheet.getByRole("button", { name: "Done" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(stub.count(ADD_TEAM)).toBe(0);
  });

  it("keeps the sheet open and shows a toast when the add fails", async () => {
    open("owner", onlyMe, {
      [ADD_TEAM]: () => errorResponse(422, "not_a_team_member", "raw"),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add teammates" }));
    const sheet = within(await screen.findByRole("dialog", { name: "Add teammates" }));
    await user.click(await sheet.findByRole("checkbox", { name: /Fran Field/ }));
    await user.click(sheet.getByRole("button", { name: "Done (add 1)" }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith(
        "Someone you picked is no longer on your team. Refresh and try again.",
      );
    });
    expect(screen.getByRole("dialog", { name: "Add teammates" })).toBeInTheDocument();
  });
});

describe("client picker (AC2, AC10)", () => {
  it("searches client contacts and links the picked one", async () => {
    const { stub } = open("owner", onlyMe, {
      [CONTACTS]: () => jsonResponse(page([dana, hana])),
      [ADD_CLIENT]: () => jsonResponse(full),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add clients" }));
    const sheet = within(await screen.findByRole("dialog", { name: "Add clients" }));
    await user.click(await sheet.findByRole("checkbox", { name: /Dana Homeowner/ }));
    await user.click(sheet.getByRole("button", { name: "Done (add 1)" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(await bodyOf(stub, ADD_CLIENT)).toEqual({ contact_id: dana.id });
    const urls = stub.calls
      .filter((c) => c.key === CONTACTS)
      .map((c) => new URL(c.request.url).searchParams.get("type"));
    expect(urls.every((type) => type === "client")).toBe(true);
  });

  it("creates a new client inline and links it", async () => {
    const created = makeContact({
      id: "0198f0a0-0000-7000-8000-00000000c009",
      name: "Nora New",
      display_name: "Nora New",
      email: null,
      phone: null,
    });
    const { stub } = open("owner", onlyMe, {
      [CONTACTS]: () => jsonResponse(page([])),
      [CREATE_CONTACT]: () => jsonResponse(created, 201),
      [ADD_CLIENT]: writes({
        ...onlyMe,
        clients: [
          {
            contact_id: created.id,
            display_name: "Nora New",
            company: null,
            email: null,
            phone: null,
            is_archived: false,
          },
        ],
      }),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add clients" }));
    const sheet = within(await screen.findByRole("dialog", { name: "Add clients" }));
    expect(await sheet.findByText("You have no client contacts yet.")).toBeInTheDocument();
    await user.click(sheet.getByRole("button", { name: "Create new client" }));
    expect(sheet.getByText("Type")).not.toBeVisible(); // S1-015 AC5: clients only
    expect(sheet.queryByRole("radio")).not.toBeInTheDocument();
    expect(sheet.queryByLabelText("Trade")).not.toBeInTheDocument();
    await user.type(await sheet.findByLabelText("Name"), "Nora New");
    await user.click(sheet.getByRole("button", { name: "Save and add client" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(await bodyOf(stub, CREATE_CONTACT)).toMatchObject({ type: "client", name: "Nora New" });
    expect(await bodyOf(stub, ADD_CLIENT)).toEqual({ contact_id: created.id });
    const clients = await clientsSection();
    expect(await clients.findByText("Nora New")).toBeInTheDocument();
  });

  it("shows a plain message when the contact is not a client", async () => {
    open("owner", onlyMe, {
      [CONTACTS]: () => jsonResponse(page([dana])),
      [ADD_CLIENT]: () => errorResponse(422, "contact_not_client", "raw"),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add clients" }));
    const sheet = within(await screen.findByRole("dialog", { name: "Add clients" }));
    await user.click(await sheet.findByRole("checkbox", { name: /Dana Homeowner/ }));
    await user.click(sheet.getByRole("button", { name: "Done (add 1)" }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith(
        "Only contacts of type Client can be added as clients.",
      );
    });
  });
});
