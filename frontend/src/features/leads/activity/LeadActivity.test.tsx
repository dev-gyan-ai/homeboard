import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi, type Handler } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { LEADS, LEAD_ID, TEAM, leadPage, leadPath, makeLead, team } from "../testData";
import type { Lead } from "../queries";
import type { TimelineEntry } from "./queries";
import {
  ADD_ACTIVITY,
  GET_FOLLOW_UP,
  NOTE_ID,
  TIMELINE,
  activityPath,
  createdEntry,
  followUpState,
  makeEntry,
} from "./testData";

beforeEach(() => {
  document.cookie = "csrf_token=tok; path=/";
});

async function bodyOf(api: ReturnType<typeof stubApi>, key: string) {
  const call = api.calls.find((c) => c.key === key);
  return (await (call as { request: Request }).request.clone().json()) as Record<string, unknown>;
}

async function openLead(
  timeline: TimelineEntry[],
  routes: Record<string, Handler> = {},
  lead: Lead = makeLead(),
) {
  let entries = timeline;
  const api = stubApi({
    [`GET ${leadPath()}`]: () => jsonResponse(lead),
    [LEADS]: () => jsonResponse(leadPage([])),
    [TEAM]: () => jsonResponse(team),
    [GET_FOLLOW_UP]: () => jsonResponse(followUpState()),
    [TIMELINE]: () => jsonResponse(entries),
    ...routes,
  });
  const result = renderRoute(`/leads/${LEAD_ID}`, signedInAs("project_manager"));
  await screen.findByRole("heading", { level: 1, name: lead.title });
  await screen.findByRole("list", { name: "Timeline" });
  return {
    ...result,
    api,
    setEntries: (next: TimelineEntry[]) => {
      entries = next;
    },
  };
}

describe("Activity composer (S1-005 AC1, AC11)", () => {
  it("logs a call with the quick-pick buttons and shows it at the top of the timeline", async () => {
    const success = vi.spyOn(toast, "success");
    const call = makeEntry({ type: "call", body: "Talked budget" });
    const { api, setEntries } = await openLead([createdEntry], {
      [ADD_ACTIVITY]: () => {
        setEntries([call, createdEntry]);
        return jsonResponse({ ...call, lead_id: LEAD_ID, kind: "call", author: call.author }, 201);
      },
    });
    const composer = screen.getByRole("form", { name: "Add to timeline" });
    const picker = within(composer).getByRole("group", { name: "Type" });
    for (const name of ["Note", "Call", "Email"]) {
      expect(within(picker).getByRole("button", { name })).toHaveClass("min-h-11");
    }
    expect(within(picker).getByRole("button", { name: "Note" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await userEvent.click(within(picker).getByRole("button", { name: "Call" }));
    expect(within(picker).getByRole("button", { name: "Call" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await userEvent.type(within(composer).getByRole("textbox"), "  Talked budget ");
    expect(within(composer).getByText("13 / 2000")).toBeInTheDocument();
    await userEvent.click(within(composer).getByRole("button", { name: "Add call" }));
    await waitFor(() => {
      expect(api.count(ADD_ACTIVITY)).toBe(1);
    });
    expect(await bodyOf(api, ADD_ACTIVITY)).toEqual({
      kind: "call",
      body: "Talked budget",
      occurred_at: null,
    });
    await waitFor(() => {
      expect(success).toHaveBeenCalledWith("Call added.");
    });
    const timeline = await screen.findByRole("list", { name: "Timeline" });
    await waitFor(() => {
      expect(within(timeline).getAllByTestId("timeline-entry")[0]).toHaveTextContent(
        "Talked budget",
      );
    });
    const first = within(timeline).getAllByTestId("timeline-entry")[0] as HTMLElement;
    expect(first).toHaveTextContent("Call");
    expect(first).toHaveTextContent("Ada Builder");
    expect(first).toHaveTextContent("Dec 2, 2026, 10:00 AM"); // org zone, America/New_York
    await waitFor(() => {
      expect(within(composer).getByRole("textbox")).toHaveValue("");
    });
  });

  it("reads the optional When in the organization's time zone", async () => {
    const { api } = await openLead([createdEntry], {
      [ADD_ACTIVITY]: () => jsonResponse(makeEntry(), 201),
    });
    const composer = screen.getByRole("form", { name: "Add to timeline" });
    await userEvent.type(within(composer).getByRole("textbox"), "Earlier call");
    fireEvent.change(within(composer).getByLabelText("When (optional)"), {
      target: { value: "2026-12-01T09:30" },
    });
    await userEvent.click(within(composer).getByRole("button", { name: "Add note" }));
    await waitFor(() => {
      expect(api.count(ADD_ACTIVITY)).toBe(1);
    });
    // 09:30 in New York (EST, UTC-5) is 14:30 UTC, whatever the browser's zone.
    expect((await bodyOf(api, ADD_ACTIVITY))["occurred_at"]).toBe("2026-12-01T14:30:00.000Z");
  });

  it("catches an empty or overlong text before sending and maps server errors", async () => {
    const { api } = await openLead([createdEntry], {
      [ADD_ACTIVITY]: () =>
        errorResponse(422, "validation_error", "Request validation failed.", {
          details: [{ field: "body.body", message: "x", code: "text_invalid" }],
        }),
    });
    const composer = screen.getByRole("form", { name: "Add to timeline" });
    const add = within(composer).getByRole("button", { name: "Add note" });
    await userEvent.click(add);
    expect(within(composer).getByRole("alert")).toHaveTextContent("Write something first.");
    fireEvent.change(within(composer).getByRole("textbox"), {
      target: { value: "x".repeat(2001) },
    });
    await userEvent.click(add);
    expect(within(composer).getByRole("alert")).toHaveTextContent("Use at most 2000 characters.");
    expect(api.count(ADD_ACTIVITY)).toBe(0);
    fireEvent.change(within(composer).getByRole("textbox"), { target: { value: "ok text" } });
    await userEvent.click(add);
    await waitFor(() => {
      expect(within(composer).getByRole("alert")).toHaveTextContent(
        "Remove special characters (such as tabs) from this text.",
      );
    });
  });

  it("is pinned to the bottom below md and an ordinary card from md (AC11)", async () => {
    await openLead([createdEntry]);
    const composer = screen.getByRole("form", { name: "Add to timeline" });
    expect(composer).toHaveClass("sticky", "bottom-0", "order-last", "md:static", "md:order-none");
    expect(composer.className).toContain("safe-area-inset-bottom");
    expect(within(composer).getByRole("button", { name: "Add note" })).toHaveClass("min-h-11");
  });
});

describe("Lead timeline (S1-005 AC2, AC3, AC12)", () => {
  it("shows system entries and 'No notes yet' when there is no manual activity", async () => {
    const won = makeEntry({
      id: "0198f0a0-0000-7000-8000-00000000b002",
      type: "status_change",
      body: null,
      from_status: "new",
      to_status: "won",
      can_edit: false,
    });
    const web = { ...createdEntry, author: null, origin: "public_form" as const };
    await openLead([won, web]);
    expect(screen.getByText("No notes yet")).toBeInTheDocument();
    const items = within(screen.getByRole("list", { name: "Timeline" })).getAllByTestId(
      "timeline-entry",
    );
    expect(items[0]).toHaveTextContent("Moved to Won");
    expect(items[1]).toHaveTextContent("Lead created");
    expect(items[1]).toHaveTextContent("by Website form");
    // System entries never offer Edit or Remove (AC2).
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  });

  it("offers Edit and Remove only where the server allows it, and shows tombstones", async () => {
    const mine = makeEntry();
    const theirs = makeEntry({
      id: "0198f0a0-0000-7000-8000-00000000a002",
      body: "Sam's note",
      can_edit: false,
      edited_at: "2026-12-03T10:00:00Z",
    });
    const tomb = makeEntry({
      id: "0198f0a0-0000-7000-8000-00000000a003",
      type: "removed",
      removed_kind: "call",
      body: null,
      can_edit: false,
    });
    await openLead([mine, theirs, tomb, createdEntry]);
    expect(screen.queryByText("No notes yet")).not.toBeInTheDocument();
    const items = within(screen.getByRole("list", { name: "Timeline" })).getAllByTestId(
      "timeline-entry",
    );
    expect(within(items[0] as HTMLElement).getByRole("button", { name: "Edit" })).toBeVisible();
    expect(within(items[1] as HTMLElement).queryByRole("button", { name: "Edit" })).toBeNull();
    expect(items[1]).toHaveTextContent("(edited)");
    expect(items[2]).toHaveTextContent("Call removed");
    expect(items[2]).toHaveTextContent("by Ada Builder");
    expect(within(items[2] as HTMLElement).queryByRole("button")).toBeNull();
  });

  it("edits an entry (author or Owner)", async () => {
    const mine = makeEntry();
    const patch = `PATCH ${activityPath(NOTE_ID)}`;
    const { api } = await openLead([mine, createdEntry], {
      [patch]: () => jsonResponse({ ...mine, lead_id: LEAD_ID, kind: "email", body: "Fixed" }),
    });
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    const dialog = await screen.findByRole("dialog", { name: "Edit entry" });
    expect(within(dialog).getByLabelText("When")).toHaveValue("2026-12-02T10:00");
    await userEvent.click(within(dialog).getByRole("button", { name: "Email" }));
    const text = within(dialog).getByLabelText("Text");
    await userEvent.clear(text);
    await userEvent.type(text, "Fixed");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(api.count(patch)).toBe(1);
    });
    expect(await bodyOf(api, patch)).toEqual({
      kind: "email",
      body: "Fixed",
      occurred_at: "2026-12-02T15:00:00.000Z",
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("removes after confirmation and explains a 403", async () => {
    const mine = makeEntry();
    const del = `DELETE ${activityPath(NOTE_ID)}`;
    let allowed = false;
    const { api } = await openLead([mine, createdEntry], {
      [del]: () =>
        allowed ? noContent() : errorResponse(403, "permission_denied", "Not allowed."),
    });
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Remove this note?" });
    expect(api.count(del)).toBe(0);
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Only the author or an Owner can change this entry.",
    );
    allowed = true;
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });
    expect(api.count(del)).toBe(2);
  });
});
