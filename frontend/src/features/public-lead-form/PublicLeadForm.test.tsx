import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { errorResponse, stubApi, type Handler } from "@/test/api";
import { jsonResponse, renderRoute } from "@/test/render";
import { newSubmissionId } from "./submissionId";

const KEY = "AbCdEfGhIjKlMnOpQrStUv";
const GET_FORM = `GET /api/v1/public/lead-forms/${KEY}`;
const SUBMIT = `POST /api/v1/public/lead-forms/${KEY}/submissions`;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const THANKS = "Thanks, Oak & Pine Builders will be in touch.";

function stubForm(submit: Handler = () => jsonResponse({ message: THANKS })) {
  return stubApi({
    [GET_FORM]: () => jsonResponse({ company_name: "Oak & Pine Builders" }),
    [SUBMIT]: submit,
  });
}

async function openForm() {
  const result = renderRoute(`/f/${KEY}`, { me: null });
  await screen.findByRole("heading", { level: 1, name: "Oak & Pine Builders" });
  return result;
}

async function bodyOf(request: Request) {
  return (await request.clone().json()) as Record<string, unknown>;
}

async function fillRequired(name = "Hannah Homeowner", email = "hannah@example.com") {
  await userEvent.type(screen.getByLabelText(/^Name/), name);
  await userEvent.type(screen.getByLabelText(/^Email/), email);
}

const send = () => userEvent.click(screen.getByRole("button", { name: "Send" }));

describe("public lead form (S1-006)", () => {
  it("AC1/AC10: shows the company name and the fields with the right types and sizes", async () => {
    stubForm();
    const { container } = await openForm();

    const name = screen.getByLabelText("Name (required)");
    const email = screen.getByLabelText("Email (required)");
    const phone = screen.getByLabelText("Phone (optional)");
    const address = screen.getByLabelText("Project address (optional)");
    const type = screen.getByLabelText("Project type (optional)");
    const message = screen.getByLabelText("Tell us about your project (optional)");

    expect(name).toHaveAttribute("autocomplete", "name");
    expect(name).toHaveAttribute("aria-required", "true");
    expect(email).toHaveAttribute("type", "email");
    expect(email).toHaveAttribute("inputmode", "email");
    expect(email).toHaveAttribute("autocomplete", "email");
    expect(phone).toHaveAttribute("type", "tel");
    expect(phone).toHaveAttribute("inputmode", "tel");
    expect(address).toHaveAttribute("autocomplete", "street-address");
    expect(type.tagName).toBe("SELECT");
    expect(Array.from((type as HTMLSelectElement).options).map((o) => o.textContent)).toEqual([
      "Choose one",
      "New build",
      "Remodel",
      "Addition",
      "Kitchen",
      "Bath",
      "Roofing",
      "Other",
    ]);
    for (const control of [name, email, phone, address, type, message]) {
      expect(control.className).toContain("text-base");
      expect(control.className).not.toContain("md:text-sm");
    }
    expect(screen.getByText("0 / 2000 characters")).toBeInTheDocument();
    // No links into the builder app (the page can be framed by other sites).
    expect(container.querySelectorAll("a")).toHaveLength(0);
  });

  it("AC5: the honeypot is hidden from people and assistive technology", async () => {
    stubForm();
    const { container } = await openForm();
    const honeypot = container.querySelector<HTMLInputElement>("#lead-form-website");
    expect(honeypot).not.toBeNull();
    expect(honeypot).toHaveAttribute("tabindex", "-1");
    expect(honeypot).toHaveAttribute("autocomplete", "off");
    expect(honeypot?.closest("[aria-hidden='true']")).not.toBeNull();
    expect(screen.queryByRole("textbox", { name: /Leave this field empty/ })).toBeNull();
  });

  it("AC2: sends the details with a submission id, no cookies or CSRF, and thanks the visitor", async () => {
    const api = stubForm();
    await openForm();
    await fillRequired();
    await userEvent.type(screen.getByLabelText(/^Phone/), "(555) 010-2000");
    await userEvent.type(screen.getByLabelText(/^Project address/), "12 Oak Street");
    await userEvent.selectOptions(screen.getByLabelText(/^Project type/), "kitchen");
    await userEvent.type(screen.getByLabelText(/^Tell us/), "New kitchen");
    expect(screen.getByText("11 / 2000 characters")).toBeInTheDocument();
    await send();

    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent(THANKS);
    await waitFor(() => {
      expect(status).toHaveFocus();
    });
    expect(api.count(SUBMIT)).toBe(1);
    expect(api.count("GET /api/v1/auth/csrf")).toBe(0);
    const request = api.calls.find((c) => c.key === SUBMIT)?.request;
    expect(request).toBeDefined();
    if (!request) return;
    expect(request.credentials).toBe("omit");
    expect(request.headers.get("X-CSRF-Token")).toBeNull();
    expect(request.headers.get("X-Organization-Id")).toBeNull();
    const body = await bodyOf(request);
    expect(body).toEqual({
      submission_id: expect.stringMatching(UUID_RE) as unknown,
      name: "Hannah Homeowner",
      email: "hannah@example.com",
      phone: "(555) 010-2000",
      address: "12 Oak Street",
      project_type: "kitchen",
      message: "New kitchen",
    });
  });

  it("AC2: a retry after a failure reuses the same submission id; the button is disabled while sending", async () => {
    let attempt = 0;
    let release: (() => void) | undefined;
    const api = stubForm(async () => {
      attempt += 1;
      if (attempt === 1) return errorResponse(500, "internal_error", "Boom");
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      return jsonResponse({ message: THANKS });
    });
    await openForm();
    await fillRequired();
    await send();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something went wrong. Please try again.");
    expect(screen.getByLabelText(/^Name/)).toHaveValue("Hannah Homeowner");

    await send();
    const sending = await screen.findByRole("button", { name: "Sending…" });
    expect(sending).toBeDisabled();
    release?.();
    await screen.findByText(THANKS);

    const ids = await Promise.all(
      api.calls
        .filter((c) => c.key === SUBMIT)
        .map(async (c) => (await bodyOf(c.request))["submission_id"]),
    );
    expect(ids).toHaveLength(2);
    expect(ids[0]).toBe(ids[1]);
  });

  it("AC4: client-side errors are inline, keep the typed values and focus an error summary", async () => {
    const api = stubForm();
    await openForm();
    await userEvent.type(screen.getByLabelText(/^Email/), "not-an-email");
    await userEvent.type(screen.getByLabelText(/^Phone/), "call me");
    await send();

    const summary = await screen.findByRole("alert");
    await waitFor(() => {
      expect(summary).toHaveFocus();
    });
    expect(summary).toHaveTextContent("Name: Enter your name.");
    expect(summary).toHaveTextContent("Email: Enter a valid email address.");
    const name = screen.getByLabelText(/^Name/);
    const email = screen.getByLabelText(/^Email/);
    expect(name).toHaveAttribute("aria-invalid", "true");
    expect(name).toHaveAccessibleDescription("Enter your name.");
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(email).toHaveValue("not-an-email");
    expect(screen.getByLabelText(/^Phone/)).toHaveValue("call me");
    expect(api.count(SUBMIT)).toBe(0);
  });

  it("AC4: a message over 2000 characters is rejected before sending", async () => {
    const api = stubForm();
    await openForm();
    await fillRequired();
    const message = screen.getByLabelText(/^Tell us/);
    await userEvent.click(message);
    await userEvent.paste("x".repeat(2001));
    await send();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Keep this to 2000 characters or fewer.",
    );
    expect(message).toHaveValue("x".repeat(2001));
    expect(api.count(SUBMIT)).toBe(0);
  });

  it("AC4: server field errors are shown inline and the values are kept", async () => {
    stubForm(() =>
      errorResponse(422, "validation_error", "Request validation failed.", {
        details: [
          {
            field: "body.email",
            message: "value is not a valid email address",
            code: "value_error",
          },
          { field: "body.project_type", message: "Input should be 'new_build'", code: "enum" },
        ],
      }),
    );
    await openForm();
    await fillRequired("Hannah", "hannah@example.test");
    await send();
    const summary = await screen.findByRole("alert");
    await waitFor(() => {
      expect(summary).toHaveFocus();
    });
    const email = screen.getByLabelText(/^Email/);
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(email).toHaveAccessibleDescription("Enter a valid email address.");
    expect(email).toHaveValue("hannah@example.test");
    expect(screen.getByLabelText(/^Project type/)).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText(/^Name/)).toHaveValue("Hannah");
  });

  it("AC5: a 429 says please try again later and keeps the form", async () => {
    stubForm(() =>
      errorResponse(429, "rate_limited", "Please try again later.", {
        headers: { "Retry-After": "600" },
      }),
    );
    await openForm();
    await fillRequired();
    await send();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Please try again later.");
    await waitFor(() => {
      expect(alert).toHaveFocus();
    });
    expect(screen.getByLabelText(/^Name/)).toHaveValue("Hannah Homeowner");
  });

  it("AC6: an unknown or disabled form shows the neutral unavailable page", async () => {
    stubApi({
      [GET_FORM]: () => errorResponse(404, "not_found", "This form isn't available."),
    });
    renderRoute(`/f/${KEY}`, { me: null });
    expect(
      await screen.findByRole("heading", { level: 1, name: "This form isn't available." }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("AC6: a form disabled after the page loaded shows the unavailable page on submit", async () => {
    stubForm(() => errorResponse(404, "not_found", "This form isn't available."));
    await openForm();
    await fillRequired();
    await send();
    expect(
      await screen.findByRole("heading", { level: 1, name: "This form isn't available." }),
    ).toBeInTheDocument();
  });

  it("a 429 while loading the page asks to try later and can retry", async () => {
    let calls = 0;
    stubApi({
      [GET_FORM]: () => {
        calls += 1;
        return calls === 1
          ? errorResponse(429, "rate_limited", "Please try again later.")
          : jsonResponse({ company_name: "Oak & Pine Builders" });
      },
    });
    renderRoute(`/f/${KEY}`, { me: null });
    expect(await screen.findByRole("alert")).toHaveTextContent("Please try again later.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Oak & Pine Builders" }),
    ).toBeInTheDocument();
  });
});

describe("newSubmissionId", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses crypto.randomUUID when available", () => {
    expect(newSubmissionId()).toMatch(UUID_RE);
  });

  it("falls back to getRandomValues outside a secure context", () => {
    const real = globalThis.crypto;
    vi.stubGlobal("crypto", { getRandomValues: real.getRandomValues.bind(real) });
    const ids = new Set(Array.from({ length: 20 }, () => newSubmissionId()));
    expect(ids.size).toBe(20);
    for (const id of ids) expect(id).toMatch(UUID_RE);
  });
});
