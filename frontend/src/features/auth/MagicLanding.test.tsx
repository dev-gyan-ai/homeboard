import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { meWith, membership, orgA, orgB } from "@/test/orgs";
import { jsonResponse, renderRoute, testMe } from "@/test/render";
import { getActiveOrgId, setActiveOrgId } from "@/features/orgs/activeOrg";

const CONSUME = "POST /api/v1/auth/magic-link/consume";
const health = () => jsonResponse({ status: "ok", version: "1", commit: null, database: true });

function openLink(token = "magic-tok") {
  window.history.replaceState(null, "", `/auth/magic#token=${token}`);
}

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

describe("MagicLinkLanding: opening the link (AC2)", () => {
  it("(a) makes no API request on load, strips the token and shows Continue", async () => {
    openLink();
    const stub = stubApi({});
    renderRoute("/auth/magic", { me: null });
    expect(await screen.findByRole("button", { name: "Continue" })).toBeEnabled();
    expect(screen.getByRole("heading", { name: "Sign in to HomeBoard" })).toBeInTheDocument();
    expect(window.location.hash).toBe("");
    expect(window.location.href).not.toContain("magic-tok");
    expect(stub.fetchMock).not.toHaveBeenCalled();
  });

  it("(b) reopening the link after leaving the page still works, and consumes once", async () => {
    openLink();
    const stub = stubApi({
      [CONSUME]: () => jsonResponse({ me: testMe, redirect: "/portal" }),
    });
    const first = renderRoute("/auth/magic", { me: null });
    await screen.findByRole("button", { name: "Continue" });
    first.unmount();
    expect(stub.fetchMock).not.toHaveBeenCalled();

    openLink();
    const user = userEvent.setup();
    const { router, queryClient } = renderRoute("/auth/magic", { me: null });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("heading", { name: "Client portal home" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/portal");
    expect(stub.count(CONSUME)).toBe(1);
    const request = stub.calls.find((c) => c.key === CONSUME)?.request;
    expect(await request?.json()).toEqual({ token: "magic-tok" });
    expect(request?.headers.get("X-CSRF-Token")).toBe("tok");
    expect(queryClient.getQueryData(["auth", "me"])).toEqual(testMe);
  });

  it("(c) a double click sends one request", async () => {
    openLink();
    let release: (r: Response) => void = () => undefined;
    const stub = stubApi({
      [CONSUME]: () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
      "GET /api/health": health,
    });
    const user = userEvent.setup();
    renderRoute("/auth/magic", { me: null });
    await user.dblClick(await screen.findByRole("button", { name: "Continue" }));
    // pending: disabled with a status spinner
    expect(screen.getByRole("button", { name: /Signing you in/ })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("Signing you in…");
    release(jsonResponse({ me: testMe, redirect: "/" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(stub.count(CONSUME)).toBe(1);
  });

  it("falls back to / when the server's redirect is not a same-site path", async () => {
    openLink();
    stubApi({
      [CONSUME]: () => jsonResponse({ me: testMe, redirect: "//evil.example" }),
      "GET /api/health": health,
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/auth/magic", { me: null });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("lets the S0-007 guard route a user without a company to onboarding", async () => {
    openLink();
    stubApi({
      [CONSUME]: () => jsonResponse({ me: meWith([]), redirect: "/" }),
      "GET /api/health": health,
    });
    const user = userEvent.setup();
    const { router } = renderRoute("/auth/magic", { me: null });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("heading", { name: "Create your company" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/onboarding/company");
  });

  it("works for a visitor signed in as someone else, dropping that user's cached data", async () => {
    openLink();
    setActiveOrgId(orgB.id);
    const other = {
      ...meWith([membership(orgA)], orgA.id),
      user: { ...testMe.user, id: "0198f0a0-0000-7000-8000-000000000099", email: "bo@example.com" },
    };
    stubApi({ [CONSUME]: () => jsonResponse({ me: other, redirect: "/select-organization" }) });
    const user = userEvent.setup();
    const { queryClient } = renderRoute("/auth/magic", { me: testMe });
    queryClient.setQueryData(["org", orgB.id, "secret"], "previous user's data");
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    await waitFor(() => {
      expect(queryClient.getQueryData(["auth", "me"])).toEqual(other);
    });
    expect(queryClient.getQueryData(["org", orgB.id, "secret"])).toBeUndefined();
    expect(getActiveOrgId()).not.toBe(orgB.id);
  });
});

describe("MagicLinkLanding: states (AC6)", () => {
  it("missing token: asks to reopen the email link and offers a new one, without Continue", async () => {
    const stub = stubApi({});
    renderRoute("/auth/magic", { me: null });
    expect(await screen.findByText("Open the link from your email again.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Email me a new link" })).toHaveAttribute(
      "href",
      "/sign-in-link",
    );
    expect(stub.fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    ["token_used", "This link was already used."],
    ["token_expired", "This link has expired."],
    ["token_invalid", "This link isn't valid."],
  ])("(d) %s: shows the message, hides Continue and offers a new link", async (code, text) => {
    openLink();
    stubApi({ [CONSUME]: () => errorResponse(400, code, "raw server text") });
    const user = userEvent.setup();
    const { queryClient } = renderRoute("/auth/magic", { me: null });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(screen.queryByText("raw server text")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Email me a new link" })).toHaveAttribute(
      "href",
      "/sign-in-link",
    );
    expect(queryClient.getQueryData(["auth", "me"])).toBeNull();
  });

  it("a server error keeps Continue so the still-unused link can be retried", async () => {
    openLink();
    let calls = 0;
    const stub = stubApi({
      [CONSUME]: () => {
        calls += 1;
        return calls === 1
          ? new Response("<html>Bad gateway</html>", { status: 502 })
          : jsonResponse({ me: testMe, redirect: "/portal" });
      },
    });
    const user = userEvent.setup();
    const { queryClient } = renderRoute("/auth/magic", { me: null });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong. Please try again.",
    );
    expect(queryClient.getQueryData(["auth", "me"])).toBeNull();
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("heading", { name: "Client portal home" })).toBeInTheDocument();
    expect(stub.count(CONSUME)).toBe(2);
  });

  it("an empty 200 body is an error, not a sign-in", async () => {
    openLink();
    stubApi({ [CONSUME]: () => new Response(null, { status: 200 }) });
    const user = userEvent.setup();
    const { router } = renderRoute("/auth/magic", { me: null });
    await user.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong.");
    expect(router.state.location.pathname).toBe("/auth/magic");
  });

  it("uses a full-width 44px Continue button (375px layout)", async () => {
    openLink();
    stubApi({});
    renderRoute("/auth/magic", { me: null });
    const button = await screen.findByRole("button", { name: "Continue" });
    expect(button).toHaveClass("w-full", "h-11");
  });
});
