import { useState, type ReactNode } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { errorResponse, stubApi } from "@/test/api";
import { orgA } from "@/test/orgs";
import { createTestQueryClient, jsonResponse } from "@/test/render";
import { TeamMemberSelect } from "./TeamMemberSelect";
import { teamKeys, useTeamMembers, type TeamMember } from "./useTeamMembers";

// The hook reads the organization ID from the _builder route context.
vi.mock("@tanstack/react-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@tanstack/react-router")>();
  return { ...actual, useRouteContext: () => ({ orgId: orgA.id }) };
});

const ada: TeamMember = {
  id: "0198f0a0-0000-7000-8000-0000000000m1",
  user_id: "0198f0a0-0000-7000-8000-0000000000u1",
  name: "Ada Lovelace",
  role: "owner",
};
const grace: TeamMember = {
  id: "0198f0a0-0000-7000-8000-0000000000m2",
  user_id: "0198f0a0-0000-7000-8000-0000000000u2",
  name: "Grace Hopper",
  role: "field",
};

const MEMBERS = "GET /api/v1/organizations/current/members";

function wrapper() {
  const queryClient = createTestQueryClient();
  const Wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, Wrapper };
}

function Picker({
  initial = null,
  allowEmpty = false,
  onPick = () => undefined,
}: {
  initial?: string | null;
  allowEmpty?: boolean;
  onPick?: (value: string | null) => void;
}) {
  const [value, setValue] = useState<string | null>(initial);
  return (
    <TeamMemberSelect
      label="Salesperson"
      value={value}
      allowEmpty={allowEmpty}
      onChange={(next) => {
        setValue(next);
        onPick(next);
      }}
    />
  );
}

describe("useTeamMembers (S1-001 AC6)", () => {
  it("loads the team for the active organization under ['org', orgId, 'team']", async () => {
    const stub = stubApi({ [MEMBERS]: () => jsonResponse([ada, grace]) });
    const { queryClient, Wrapper } = wrapper();
    const { result } = renderHook(() => useTeamMembers(), { wrapper: Wrapper });
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(result.current.data).toEqual([ada, grace]);
    expect(teamKeys.list(orgA.id)).toEqual(["org", orgA.id, "team"]);
    expect(queryClient.getQueryData(teamKeys.list(orgA.id))).toEqual([ada, grace]);
    const call = stub.calls.find((c) => c.key === MEMBERS);
    expect(call?.request.headers.get("X-Organization-Id")).toBe(orgA.id);
  });

  it("treats an empty-body error as an error", async () => {
    stubApi({ [MEMBERS]: () => new Response(null, { status: 502 }) });
    const { Wrapper } = wrapper();
    const { result } = renderHook(() => useTeamMembers(), { wrapper: Wrapper });
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
  });
});

describe("TeamMemberSelect (S1-001)", () => {
  it("lists teammates by name and role and reports the picked user_id", async () => {
    stubApi({ [MEMBERS]: () => jsonResponse([ada, grace]) });
    const onPick = vi.fn();
    const user = userEvent.setup();
    const { Wrapper } = wrapper();
    render(<Picker onPick={onPick} />, { wrapper: Wrapper });
    const select = await screen.findByRole("combobox", { name: "Salesperson" });
    await screen.findByRole("option", { name: "Ada Lovelace (Owner)" });
    expect(screen.getByRole("option", { name: "Grace Hopper (Field)" })).toBeInTheDocument();
    expect(select).toHaveClass("h-11");
    await user.selectOptions(select, "Grace Hopper (Field)");
    expect(onPick).toHaveBeenLastCalledWith(grace.user_id);
    expect(select).toHaveValue(grace.user_id);
  });

  it("offers an empty choice when allowed, which reports null", async () => {
    stubApi({ [MEMBERS]: () => jsonResponse([ada]) });
    const onPick = vi.fn();
    const user = userEvent.setup();
    const { Wrapper } = wrapper();
    render(<Picker initial={ada.user_id} allowEmpty onPick={onPick} />, { wrapper: Wrapper });
    const select = await screen.findByRole("combobox", { name: "Salesperson" });
    await screen.findByRole("option", { name: "Ada Lovelace (Owner)" });
    await user.selectOptions(select, "No one");
    expect(onPick).toHaveBeenLastCalledWith(null);
  });

  it("keeps a stored user who left the team selected as a former teammate", async () => {
    stubApi({ [MEMBERS]: () => jsonResponse([ada]) });
    const { Wrapper } = wrapper();
    const gone = "0198f0a0-0000-7000-8000-0000000000u9";
    render(<Picker initial={gone} />, { wrapper: Wrapper });
    const select = await screen.findByRole("combobox", { name: "Salesperson" });
    await screen.findByRole("option", { name: "Former teammate" });
    expect(select).toHaveValue(gone);
  });

  it("is disabled with a loading option while the team loads", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => undefined)),
    );
    const { Wrapper } = wrapper();
    render(<Picker />, { wrapper: Wrapper });
    expect(screen.getByRole("combobox", { name: "Salesperson" })).toBeDisabled();
    expect(screen.getByRole("option", { name: "Loading team…" })).toBeInTheDocument();
  });

  it("shows a friendly error with a retry that reloads the team", async () => {
    let fail = true;
    stubApi({
      [MEMBERS]: () =>
        fail ? errorResponse(500, "internal_error", "Traceback: boom") : jsonResponse([ada, grace]),
    });
    const user = userEvent.setup();
    const { Wrapper } = wrapper();
    render(<Picker />, { wrapper: Wrapper });
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't load your team.");
    expect(screen.queryByText(/Traceback/)).not.toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Salesperson" })).toBeDisabled();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("option", { name: "Grace Hopper (Field)" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Salesperson" })).toBeEnabled();
  });

  it("says so when the team is empty", async () => {
    stubApi({ [MEMBERS]: () => jsonResponse([]) });
    const { Wrapper } = wrapper();
    render(<Picker />, { wrapper: Wrapper });
    expect(await screen.findByText("No teammates yet.")).toBeInTheDocument();
  });
});
