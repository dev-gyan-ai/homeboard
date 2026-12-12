import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { jsonResponse, renderRoute, testMe } from "@/test/render";

const CONFIG = "GET /api/v1/auth/config";
const USERS = "GET /api/v1/auth/dev-login/users";
const LOGIN = "POST /api/v1/auth/dev-login";
const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

const seeded = [
  {
    user_id: "0198f0a0-0000-7000-8000-0000000000c1",
    email: "owner.acme@example.com",
    name: "Olive Owner",
    organizations: ["Acme Builders"],
  },
  {
    user_id: "0198f0a0-0000-7000-8000-0000000000c2",
    email: "owner.beta@example.com",
    name: "Bea Owner",
    organizations: ["Beta Remodeling"],
  },
];

const config = (devLogin: boolean) => () => jsonResponse({ providers: [], dev_login: devLogin });

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

function panel() {
  return within(screen.getByRole("region", { name: "Log in as…" }));
}

describe("DevLoginPanel (AC7, AC8)", () => {
  it("is hidden and never lists users when dev_login is false", async () => {
    const stub = stubApi({ [CONFIG]: config(false), [USERS]: () => jsonResponse(seeded) });
    renderRoute("/sign-in", { me: null });
    await screen.findByRole("button", { name: "Sign in" });
    await waitFor(() => {
      expect(stub.count(CONFIG)).toBe(1);
    });
    expect(screen.queryByRole("region", { name: "Log in as…" })).not.toBeInTheDocument();
    expect(screen.queryByText("Local development only.")).not.toBeInTheDocument();
    expect(stub.count(USERS)).toBe(0);
  });

  it("is hidden when the config request fails, and sign-in still works", async () => {
    stubApi({ [CONFIG]: () => new Response(null, { status: 500 }) });
    renderRoute("/sign-in", { me: null });
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeEnabled();
    expect(screen.queryByRole("region", { name: "Log in as…" })).not.toBeInTheDocument();
  });

  it("lists the seeded users when enabled, labelled local-only, with 44px buttons", async () => {
    stubApi({ [CONFIG]: config(true), [USERS]: () => jsonResponse(seeded) });
    renderRoute("/sign-in", { me: null });
    const olive = await screen.findByRole("button", { name: /Olive Owner/ });
    expect(olive).toHaveTextContent("owner.acme@example.com");
    expect(olive).toHaveTextContent("Acme Builders");
    expect(olive).toHaveClass("min-h-11", "w-full");
    expect(panel().getByText("Local development only.")).toBeInTheDocument();
    expect(panel().getAllByRole("button")).toHaveLength(2);
  });

  it("shows the loading, empty and error states of the user list", async () => {
    let release: (r: Response) => void = () => undefined;
    stubApi({
      [CONFIG]: config(true),
      [USERS]: () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    });
    renderRoute("/sign-in", { me: null });
    expect(await screen.findByText("Loading users…")).toBeInTheDocument();
    release(jsonResponse([]));
    expect(await screen.findByText(/No users yet/)).toBeInTheDocument();
  });

  it("shows an error with a retry when the list fails", async () => {
    let calls = 0;
    stubApi({
      [CONFIG]: config(true),
      [USERS]: () => {
        calls += 1;
        return calls === 1 ? errorResponse(500, "internal_error", "boom") : jsonResponse(seeded);
      },
    });
    const user = userEvent.setup();
    renderRoute("/sign-in", { me: null });
    expect(await screen.findByText("Couldn't load the users.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: /Olive Owner/ })).toBeInTheDocument();
  });

  it("signs in with one click and lands on the redirect", async () => {
    const stub = stubApi({
      [CONFIG]: config(true),
      [USERS]: () => jsonResponse(seeded),
      [LOGIN]: () => jsonResponse(testMe),
      "GET /api/health": health,
    });
    const user = userEvent.setup();
    const { router, queryClient } = renderRoute("/sign-in?redirect=%2Fportal", { me: null });
    await user.click(await screen.findByRole("button", { name: /Olive Owner/ }));
    expect(await screen.findByRole("heading", { name: "Client portal home" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/portal");
    expect(stub.count(LOGIN)).toBe(1);
    const request = stub.calls.find((c) => c.key === LOGIN)?.request;
    expect(await request?.json()).toEqual({ user_id: seeded[0]?.user_id });
    expect(request?.headers.get("X-CSRF-Token")).toBe("tok");
    expect(queryClient.getQueryData(["auth", "me"])).toEqual(testMe);
  });

  it("shows plain wording when the login is refused (404) and stays signed out", async () => {
    stubApi({
      [CONFIG]: config(true),
      [USERS]: () => jsonResponse(seeded),
      [LOGIN]: () => errorResponse(404, "not_found", "Not Found"),
    });
    const user = userEvent.setup();
    const { router, queryClient } = renderRoute("/sign-in", { me: null });
    await user.click(await screen.findByRole("button", { name: /Bea Owner/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "That user is no longer available, or dev login is turned off.",
    );
    expect(router.state.location.pathname).toBe("/sign-in");
    expect(queryClient.getQueryData(["auth", "me"])).toBeNull();
  });
});
