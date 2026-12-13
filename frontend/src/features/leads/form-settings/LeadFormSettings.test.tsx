import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { FORMS, PATCH_FORM, ROTATE_FORM, makeForm } from "./testData";

vi.mock("sonner", async (importOriginal) => {
  const actual = await importOriginal<typeof import("sonner")>();
  return { ...actual, toast: { success: vi.fn(), error: vi.fn() } };
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

async function open(role: "owner" | "project_manager" = "owner") {
  const result = renderRoute("/leads/website-form", signedInAs(role));
  await screen.findByRole("switch", { name: "Accept website inquiries" });
  return result;
}

describe("Website lead form settings (S1-007)", () => {
  it("AC1/AC8: shows the status, the link and the ready-to-copy snippet", async () => {
    const form = makeForm();
    stubApi({ [FORMS]: () => jsonResponse([form]) });
    await open();
    expect(screen.getByRole("switch", { name: "Accept website inquiries" })).toBeChecked();
    expect(screen.getByLabelText("Form link")).toHaveValue(form.public_url);
    expect(screen.getByLabelText("Form link")).toHaveAttribute("readonly");
    expect(screen.getByLabelText("Embed snippet")).toHaveTextContent(
      `<iframe src="${form.public_url}"`,
    );
    expect(screen.getByRole("button", { name: "Copy link" })).toHaveClass("h-11");
    expect(screen.getByRole("button", { name: "Copy snippet" })).toHaveClass("h-11");
    expect(screen.getByRole("heading", { level: 1, name: "Website form" })).toBeInTheDocument();
  });

  it("AC2: Copy link and Copy snippet place the exact text on the clipboard", async () => {
    const form = makeForm();
    stubApi({ [FORMS]: () => jsonResponse([form]) });
    await open();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await userEvent.click(screen.getByRole("button", { name: "Copy link" }));
    await userEvent.click(screen.getByRole("button", { name: "Copy snippet" }));
    expect(writeText).toHaveBeenNthCalledWith(1, form.public_url);
    expect(writeText).toHaveBeenNthCalledWith(2, form.embed_snippet);
    expect(toast.success).toHaveBeenCalledWith("Copied");
  });

  it("AC2: blocked clipboard selects the text and explains how to copy by hand", async () => {
    stubApi({ [FORMS]: () => jsonResponse([makeForm()]) });
    await open();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockRejectedValue(new Error("denied")) },
      configurable: true,
    });
    await userEvent.click(screen.getByRole("button", { name: "Copy snippet" }));
    expect(await screen.findByText(/Copy blocked by your browser/)).toBeInTheDocument();
    expect(window.getSelection()?.toString()).toContain("<iframe");
  });

  it("AC5: Preview opens the hosted form in a new tab", async () => {
    const form = makeForm();
    stubApi({ [FORMS]: () => jsonResponse([form]) });
    await open();
    const preview = screen.getByRole("link", { name: /Preview/ });
    expect(preview).toHaveAttribute("href", form.public_url);
    expect(preview).toHaveAttribute("target", "_blank");
    expect(preview).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("AC5: when the form is off, says so and shows the preview as unavailable", async () => {
    stubApi({ [FORMS]: () => jsonResponse([makeForm({ enabled: false })]) });
    await open();
    expect(screen.getByRole("switch", { name: "Accept website inquiries" })).not.toBeChecked();
    expect(screen.getByText(/The form is off/)).toBeInTheDocument();
    expect(screen.getByText("Preview unavailable while the form is off.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Preview/ })).not.toBeInTheDocument();
  });

  it("AC3: turning the form off saves it and confirms", async () => {
    let enabled = true;
    const api = stubApi({
      [FORMS]: () => jsonResponse([makeForm({ enabled })]),
      [PATCH_FORM]: async (request) => {
        enabled = ((await request.json()) as { enabled: boolean }).enabled;
        return jsonResponse(makeForm({ enabled }));
      },
    });
    await open();
    await userEvent.click(screen.getByRole("switch", { name: "Accept website inquiries" }));
    await waitFor(() => {
      expect(screen.getByRole("switch", { name: "Accept website inquiries" })).not.toBeChecked();
    });
    expect(api.count(PATCH_FORM)).toBe(1);
    expect(toast.success).toHaveBeenCalledWith("Website form is off.");
    expect(screen.getByText("Preview unavailable while the form is off.")).toBeInTheDocument();
  });

  it("AC3: a failed save keeps the old state and says so", async () => {
    stubApi({
      [FORMS]: () => jsonResponse([makeForm()]),
      [PATCH_FORM]: () => errorResponse(500, "internal_error", "boom"),
    });
    await open();
    await userEvent.click(screen.getByRole("switch", { name: "Accept website inquiries" }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalled();
    });
    expect(screen.getByRole("switch", { name: "Accept website inquiries" })).toBeChecked();
  });

  it("AC4: a new link needs a confirmation that warns the old link stops working", async () => {
    const fresh = makeForm({
      public_url: "https://app.example.test/f/NewKeyNewKeyNewKeyNew1",
      key_rotated_at: "2026-12-12T11:00:00Z",
    });
    const api = stubApi({
      [FORMS]: () => jsonResponse([makeForm()]),
      [ROTATE_FORM]: () => jsonResponse(fresh),
    });
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Create a new link" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(
      within(dialog).getByText(/Your current link and any snippet you've pasted will stop working/),
    ).toBeInTheDocument();
    expect(api.count(ROTATE_FORM)).toBe(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(api.count(ROTATE_FORM)).toBe(0);

    await userEvent.click(screen.getByRole("button", { name: "Create a new link" }));
    await userEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Create new link",
      }),
    );
    await waitFor(() => {
      expect(screen.getByLabelText("Form link")).toHaveValue(fresh.public_url);
    });
    expect(api.count(ROTATE_FORM)).toBe(1);
  });

  it("AC6: Office and Field get the not-allowed screen and make no request", async () => {
    for (const role of ["office", "field"] as const) {
      const api = stubApi({});
      const { unmount } = renderRoute("/leads/website-form", signedInAs(role));
      expect(
        await screen.findByRole("heading", { name: "You don't have access to this page" }),
      ).toBeInTheDocument();
      expect(api.calls.filter((c) => c.key.includes("/lead-forms"))).toHaveLength(0);
      unmount();
    }
  });

  it("AC6: a Project Manager can open it", async () => {
    stubApi({ [FORMS]: () => jsonResponse([makeForm()]) });
    await open("project_manager");
  });

  it("AC9: the snippet scrolls inside its own box, and the page never does", async () => {
    stubApi({ [FORMS]: () => jsonResponse([makeForm()]) });
    await open();
    const box = screen.getByLabelText("Embed snippet").parentElement;
    expect(box).toHaveClass("overflow-x-auto", "max-w-full", "min-w-0");
    expect(screen.getByLabelText("Embed snippet")).toHaveClass("whitespace-pre");
  });

  it("shows an error with a retry, never an empty screen, when loading fails", async () => {
    stubApi({ [FORMS]: () => errorResponse(500, "internal_error", "boom") });
    renderRoute("/leads/website-form", signedInAs("owner"));
    expect(await screen.findByText("We couldn't load the form settings.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
