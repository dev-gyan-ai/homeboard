import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { errorResponse, stubApi } from "@/test/api";
import { jsonResponse, renderRoute } from "@/test/render";

const REQUEST = "POST /api/v1/auth/magic-link";
const accepted = () => jsonResponse({ status: "accepted" }, 202);

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function requestLink(user: ReturnType<typeof userEvent.setup>, email = "ada@example.com") {
  await user.type(await screen.findByLabelText("Email"), email);
  await user.click(screen.getByRole("button", { name: "Email me a link" }));
}

describe("SignInLinkPage (AC1, AC6)", () => {
  it("sends the email and the redirect, then shows the neutral confirmation", async () => {
    const stub = stubApi({ [REQUEST]: accepted });
    const user = userEvent.setup();
    renderRoute("/sign-in-link?redirect=%2Fportal%2Fp1", { me: null });
    await requestLink(user);
    expect(await screen.findByText("Check your email for a sign-in link.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("If an account exists");
    expect(document.body.textContent).not.toMatch(/no account|not found|registered/i);
    const request = stub.calls.find((c) => c.key === REQUEST)?.request;
    expect(await request?.json()).toEqual({ email: "ada@example.com", redirect: "/portal/p1" });
  });

  it("omits the redirect when there is none and never sends an off-site one", async () => {
    const stub = stubApi({ [REQUEST]: accepted });
    const user = userEvent.setup();
    renderRoute("/sign-in-link?redirect=https%3A%2F%2Fevil.example", { me: null });
    await requestLink(user);
    await screen.findByText("Check your email for a sign-in link.");
    const request = stub.calls.find((c) => c.key === REQUEST)?.request;
    expect(await request?.json()).toEqual({ email: "ada@example.com", redirect: "/" });
  });

  it("prefills the email from the search params", async () => {
    stubApi({});
    renderRoute("/sign-in-link?email=bo%40example.com", { me: null });
    expect(await screen.findByLabelText("Email")).toHaveValue("bo@example.com");
  });

  it("validates the email before calling the API", async () => {
    const stub = stubApi({ [REQUEST]: accepted });
    const user = userEvent.setup();
    renderRoute("/sign-in-link", { me: null });
    await user.click(await screen.findByRole("button", { name: "Email me a link" }));
    expect(await screen.findByText("Enter your email address.")).toBeInTheDocument();
    expect(stub.count(REQUEST)).toBe(0);
  });

  it("shows the loading state while the request is pending", async () => {
    let release: (r: Response) => void = () => undefined;
    stubApi({
      [REQUEST]: () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    });
    const user = userEvent.setup();
    renderRoute("/sign-in-link", { me: null });
    await requestLink(user);
    expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
    release(accepted());
    expect(await screen.findByText("Check your email for a sign-in link.")).toBeInTheDocument();
  });

  it("shows the wait time on 429 (AC4)", async () => {
    stubApi({
      [REQUEST]: () =>
        errorResponse(429, "rate_limited", "raw", { headers: { "Retry-After": "600" } }),
    });
    const user = userEvent.setup();
    renderRoute("/sign-in-link", { me: null });
    await requestLink(user);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many requests. Try again in 10 minutes.",
    );
    expect(screen.queryByText("Check your email for a sign-in link.")).not.toBeInTheDocument();
  });

  it("maps a server 422 on the email to friendly text", async () => {
    stubApi({
      [REQUEST]: () =>
        errorResponse(422, "validation_error", "x", {
          details: [
            {
              field: "body.email",
              message: "value is not a valid email address: special-use",
              code: "value_error",
            },
          ],
        }),
    });
    const user = userEvent.setup();
    renderRoute("/sign-in-link", { me: null });
    await requestLink(user, "a@b.local");
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/special-use/);
  });

  it("a 5xx with an empty body is an error, never the confirmation", async () => {
    stubApi({ [REQUEST]: () => new Response(null, { status: 500 }) });
    const user = userEvent.setup();
    renderRoute("/sign-in-link", { me: null });
    await requestLink(user);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong. Please try again.",
    );
    expect(screen.queryByText("Check your email for a sign-in link.")).not.toBeInTheDocument();
  });

  it("is linked from the sign-in page with the redirect passed along", async () => {
    stubApi({});
    renderRoute("/sign-in?redirect=%2Fportal", { me: null });
    expect(await screen.findByRole("link", { name: "Email me a sign-in link" })).toHaveAttribute(
      "href",
      "/sign-in-link?redirect=%2Fportal",
    );
  });
});
