import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import {
  FOLDERS,
  LIST,
  filesPage,
  foldersResponse,
  makeFile,
  path,
  resetFixtures,
  sampleTree,
  stubMedia,
} from "./testFixtures";

vi.mock("../browser", () => ({ startDownload: vi.fn(), openBlankTab: vi.fn() }));
vi.mock("sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

beforeEach(() => {
  resetFixtures();
  vi.mocked(toast.success).mockReset();
  vi.mocked(toast.error).mockReset();
  stubMedia();
});

async function openFileMenu(name: string) {
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: `Actions for ${name}` }));
  return user;
}

describe("Move to… (S1-012 AC4, AC11)", () => {
  it("opens a sheet with Unfiled and the folder tree as 44 px rows, and moves the file", async () => {
    const { plans, all } = sampleTree();
    const file = makeFile({ name: "Site plan.pdf" });
    const move = `POST /api/v1/files/${file.id}/move`;
    const api = stubApi({
      [FOLDERS]: foldersResponse(all),
      [LIST]: filesPage([file]),
      [move]: () => jsonResponse({ ...file, folder_id: plans.id }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFileMenu("Site plan.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Move to…" }));
    const sheet = await screen.findByRole("dialog", { name: /Move Site plan\.pdf/ });
    const rows = within(sheet).getAllByRole("button", {
      name: /^(Unfiled|Permits|Plans|Structural|Rev A)/,
    });
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining("Unfiled"),
      "Permits",
      "Plans",
      "Structural",
      "Rev A",
    ]);
    for (const row of rows) expect(row).toHaveClass("h-11");
    expect(within(sheet).getByRole("button", { name: /^Unfiled/ })).toBeDisabled(); // already there

    await user.click(within(sheet).getByRole("button", { name: "Plans" }));
    await waitFor(() => {
      expect(api.count(move)).toBe(1);
    });
    expect(
      await api.calls
        .find((c) => c.key === move)
        ?.request.clone()
        .json(),
    ).toEqual({
      folder_id: plans.id,
    });
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith("Site plan.pdf moved to Plans.");
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: /Move Site plan/ })).not.toBeInTheDocument();
    });
  });

  it("moves a filed document back to Unfiled with a null folder", async () => {
    const { plans, all } = sampleTree();
    const file = makeFile({ name: "Filed.pdf", folder_id: plans.id });
    const move = `POST /api/v1/files/${file.id}/move`;
    const api = stubApi({
      [FOLDERS]: foldersResponse(all),
      [LIST]: filesPage([file]),
      [move]: () => jsonResponse({ ...file, folder_id: null }),
    });
    renderRoute(`${path}?folder=${plans.id}`, signedInAs("owner"));
    const user = await openFileMenu("Filed.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Move to…" }));
    const sheet = await screen.findByRole("dialog", { name: /Move Filed\.pdf/ });
    expect(within(sheet).getByRole("button", { name: /^Plans/ })).toBeDisabled();
    await user.click(within(sheet).getByRole("button", { name: /^Unfiled/ }));
    await waitFor(() => {
      expect(api.count(move)).toBe(1);
    });
    expect(
      await api.calls
        .find((c) => c.key === move)
        ?.request.clone()
        .json(),
    ).toEqual({
      folder_id: null,
    });
  });

  it("keeps the sheet open and says so when the move is refused", async () => {
    const { all } = sampleTree();
    const file = makeFile({ name: "Stuck.pdf" });
    stubApi({
      [FOLDERS]: foldersResponse(all),
      [LIST]: filesPage([file]),
      [`POST /api/v1/files/${file.id}/move`]: () =>
        errorResponse(404, "not_found", "Folder not found."),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFileMenu("Stuck.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Move to…" }));
    const sheet = await screen.findByRole("dialog", { name: /Move Stuck\.pdf/ });
    await user.click(within(sheet).getByRole("button", { name: "Plans" }));
    expect(
      await within(sheet).findByText("This folder no longer exists. Refresh the list."),
    ).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
  });
});

describe("Share a file (S1-012 AC5)", () => {
  it("saves each flag at once from the file menu, and the menu stays open", async () => {
    const file = makeFile({ name: "Contract.pdf" });
    const sharing = `PATCH /api/v1/files/${file.id}/sharing`;
    const api = stubApi({
      [FOLDERS]: foldersResponse([]),
      [LIST]: filesPage([file]),
      [sharing]: () => jsonResponse({ ...file, visible_to_client: true }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFileMenu("Contract.pdf");
    const client = await screen.findByRole("menuitemcheckbox", { name: "Share with client" });
    expect(client).not.toBeChecked();
    await user.click(client);
    await waitFor(() => {
      expect(api.count(sharing)).toBe(1);
    });
    expect(
      await api.calls
        .find((c) => c.key === sharing)
        ?.request.clone()
        .json(),
    ).toEqual({
      visible_to_client: true,
    });
    expect(screen.getByRole("menuitemcheckbox", { name: "Share with subs" })).toBeInTheDocument();
  });

  it("shows a small badge for each flag that is on", async () => {
    const client = makeFile({ name: "A.pdf", visible_to_client: true });
    const both = makeFile({ name: "B.pdf", visible_to_client: true, visible_to_subs: true });
    const none = makeFile({ name: "C.pdf" });
    stubApi({ [FOLDERS]: foldersResponse([]), [LIST]: filesPage([client, both, none]) });
    renderRoute(path, signedInAs("owner"));
    const list = await screen.findByRole("list", { name: "Files" });
    const [a, b, c] = within(list).getAllByRole("listitem") as [
      HTMLElement,
      HTMLElement,
      HTMLElement,
    ];
    expect(within(a).getByLabelText("Shared with client")).toHaveTextContent("Client");
    expect(within(a).queryByLabelText("Shared with subs")).not.toBeInTheDocument();
    expect(within(b).getByLabelText("Shared with client")).toBeInTheDocument();
    expect(within(b).getByLabelText("Shared with subs")).toHaveTextContent("Subs");
    expect(within(c).queryByLabelText(/Shared with/)).not.toBeInTheDocument();
  });

  it("a failed save says so", async () => {
    const file = makeFile({ name: "Nope.pdf" });
    stubApi({
      [FOLDERS]: foldersResponse([]),
      [LIST]: filesPage([file]),
      [`PATCH /api/v1/files/${file.id}/sharing`]: () =>
        errorResponse(403, "permission_denied", "No"),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFileMenu("Nope.pdf");
    await user.click(await screen.findByRole("menuitemcheckbox", { name: "Share with subs" }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith("You don't have permission to change sharing.");
    });
  });
});
