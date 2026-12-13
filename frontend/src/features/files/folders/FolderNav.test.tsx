import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { DESKTOP_QUERY } from "@/lib/useMediaQuery";
import {
  FOLDERS,
  LIST,
  filesPage,
  foldersResponse,
  makeFile,
  makeFolder,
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
  stubMedia(); // a phone unless a test asks for the desktop
});

describe("Folder navigation on a phone (S1-012 AC11, AC12)", () => {
  it("shows a breadcrumb and the child folders as 44 px rows, and the first crumb goes back to the top", async () => {
    const { plans, structural, all } = sampleTree();
    stubApi({ [FOLDERS]: foldersResponse(all), [LIST]: filesPage([]) });
    const user = userEvent.setup();
    const { router } = renderRoute(path, signedInAs("owner"));

    const list = await screen.findByRole("list", { name: "Folders" });
    expect(screen.queryByRole("navigation", { name: "Folders" })).not.toBeInTheDocument(); // no tree
    const rows = within(list).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining("Permits"),
      expect.stringContaining("Plans"),
    ]);
    for (const row of rows) expect(row).toHaveClass("min-h-11");
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByText("Files")).toHaveAttribute("aria-current", "page");

    await user.click(within(list).getByRole("button", { name: /^Plans/ }));
    await waitFor(() => {
      expect(router.state.location.search).toMatchObject({ folder: plans.id });
    });
    // inside Plans: crumbs "Files > Plans" and its child folder
    await within(await screen.findByRole("navigation", { name: "Breadcrumb" })).findByText("Plans");
    expect(screen.getByRole("button", { name: "Files" })).toBeInTheDocument();
    const inner = await screen.findByRole("list", { name: "Folders" });
    await user.click(within(inner).getByRole("button", { name: /^Structural/ }));
    await waitFor(() => {
      expect(router.state.location.search).toMatchObject({ folder: structural.id });
    });
    const trail = await screen.findByRole("navigation", { name: "Breadcrumb" });
    expect(within(trail).getByRole("button", { name: "Plans" })).toBeInTheDocument();
    expect(within(trail).getByText("Structural")).toHaveAttribute("aria-current", "page");

    // AC12: the first crumb always gets back to the top
    await user.click(within(trail).getByRole("button", { name: "Files" }));
    await waitFor(() => {
      expect(router.state.location.search).not.toHaveProperty("folder");
    });
    expect(await screen.findByRole("button", { name: /^Plans/ })).toBeInTheDocument();
  });

  it("AC12: an empty folder says 'This folder is empty'", async () => {
    const empty = makeFolder({ name: "Empty one" });
    stubApi({ [FOLDERS]: foldersResponse([empty]), [LIST]: filesPage([]) });
    renderRoute(`${path}?folder=${empty.id}`, signedInAs("owner"));
    expect(await screen.findByText("This folder is empty")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Files" })).toBeInTheDocument();
  });

  it("AC2: nothing can be created inside a third-level folder (the message says why)", async () => {
    const { revA, all } = sampleTree();
    stubApi({ [FOLDERS]: foldersResponse(all), [LIST]: filesPage([]) });
    renderRoute(`${path}?folder=${revA.id}`, signedInAs("owner"));
    const button = await screen.findByRole("button", { name: "New folder" });
    expect(button).toBeDisabled();
    expect(screen.getByText("Folders can be at most 3 levels deep.")).toBeInTheDocument();
  });

  it("a folder that no longer exists sends the user back to the top", async () => {
    const { all } = sampleTree();
    stubApi({ [FOLDERS]: foldersResponse(all), [LIST]: filesPage([]) });
    const { router } = renderRoute(
      `${path}?folder=0198f0a0-0000-7000-8000-00000000dead`,
      signedInAs("owner"),
    );
    await waitFor(() => {
      expect(router.state.location.search).not.toHaveProperty("folder");
    });
  });

  it("shows a retry instead of folders when they can't be loaded, and the files still list", async () => {
    stubApi({
      [FOLDERS]: () => errorResponse(500, "server_error", "Boom"),
      [LIST]: filesPage([makeFile({ name: "Still here.pdf" })]),
    });
    renderRoute(path, signedInAs("owner"));
    expect(await screen.findByRole("button", { name: "Retry folders" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Still here.pdf" })).toBeInTheDocument();
  });

  it("badges show which folders are shared", async () => {
    const shared = makeFolder({ name: "Shared one", visible_to_client: true });
    const both = makeFolder({ name: "Both", visible_to_client: true, visible_to_subs: true });
    const none = makeFolder({ name: "Private" });
    stubApi({ [FOLDERS]: foldersResponse([both, none, shared]), [LIST]: filesPage([]) });
    renderRoute(path, signedInAs("owner"));
    const list = await screen.findByRole("list", { name: "Folders" });
    const rowOf = (name: string) => {
      const row = within(list)
        .getAllByRole("listitem")
        .find((item) => item.textContent.includes(name));
      if (!row) throw new Error(`no row ${name}`);
      return row;
    };
    expect(within(rowOf("Shared one")).getByLabelText("Shared with client")).toBeInTheDocument();
    expect(
      within(rowOf("Shared one")).queryByLabelText("Shared with subs"),
    ).not.toBeInTheDocument();
    expect(within(rowOf("Both")).getByLabelText("Shared with subs")).toBeInTheDocument();
    expect(within(rowOf("Private")).queryByLabelText(/Shared with/)).not.toBeInTheDocument();
  });
});

describe("Folder tree on a desktop (S1-012 AC2, AC4)", () => {
  beforeEach(() => {
    stubMedia(DESKTOP_QUERY);
  });

  it("shows Unfiled and the folders, expands to three levels, and selects a folder", async () => {
    const { plans, all } = sampleTree();
    stubApi({ [FOLDERS]: foldersResponse(all), [LIST]: filesPage([]) });
    const user = userEvent.setup();
    const { router } = renderRoute(path, signedInAs("owner"));
    const tree = await screen.findByRole("navigation", { name: "Folders" });
    expect(within(tree).getByRole("button", { name: "Unfiled" })).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(within(tree).queryByRole("button", { name: /^Structural/ })).not.toBeInTheDocument();
    await user.click(within(tree).getByRole("button", { name: "Expand Plans" }));
    await user.click(within(tree).getByRole("button", { name: "Expand Structural" }));
    expect(within(tree).getByRole("button", { name: /^Rev A/ })).toBeInTheDocument();

    await user.click(within(tree).getByRole("button", { name: /^Plans/ }));
    await waitFor(() => {
      expect(router.state.location.search).toMatchObject({ folder: plans.id });
    });
    expect(await within(tree).findByRole("button", { name: /^Plans/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("AC4: dropping a dragged file on a folder (or on Unfiled) moves it there", async () => {
    const { plans, permits, all } = sampleTree();
    const file = makeFile({ name: "Drag me.pdf", folder_id: plans.id });
    const move = `POST /api/v1/files/${file.id}/move`;
    const api = stubApi({
      [FOLDERS]: foldersResponse(all),
      [LIST]: filesPage([file]),
      [move]: () => jsonResponse(file),
    });
    renderRoute(`${path}?folder=${plans.id}`, signedInAs("owner"));
    const tree = await screen.findByRole("navigation", { name: "Folders" });
    const drag = {
      dataTransfer: {
        types: ["application/x-bm-file-id"],
        getData: (type: string) => (type === "application/x-bm-file-id" ? file.id : ""),
        files: [],
      },
    };
    const target = within(tree).getByRole("button", { name: /^Permits/ }).parentElement;
    if (!target) throw new Error("no row");
    fireEvent.dragOver(target, drag);
    fireEvent.drop(target, drag);
    await waitFor(() => {
      expect(api.count(move)).toBe(1);
    });
    const [first] = api.calls.filter((c) => c.key === move);
    expect(await first?.request.clone().json()).toEqual({ folder_id: permits.id });

    const unfiled = within(tree).getByRole("button", { name: "Unfiled" }).parentElement;
    if (!unfiled) throw new Error("no row");
    fireEvent.drop(unfiled, drag);
    await waitFor(() => {
      expect(api.count(move)).toBe(2);
    });
    const second = api.calls.filter((c) => c.key === move)[1];
    expect(await second?.request.clone().json()).toEqual({ folder_id: null });
  });

  it("ignores a drop that carries no file", async () => {
    const { all } = sampleTree();
    const api = stubApi({ [FOLDERS]: foldersResponse(all), [LIST]: filesPage([]) });
    renderRoute(path, signedInAs("owner"));
    const tree = await screen.findByRole("navigation", { name: "Folders" });
    const target = within(tree).getByRole("button", { name: /^Permits/ }).parentElement;
    if (!target) throw new Error("no row");
    fireEvent.drop(target, { dataTransfer: { types: ["Files"], getData: () => "", files: [] } });
    expect(api.calls.filter((c) => c.key.includes("/move"))).toHaveLength(0);
  });
});

describe("Folder menu: rename, sharing, remove (S1-012 AC3, AC5, AC7)", () => {
  async function openFolderMenu(name: string) {
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: `Actions for folder ${name}` }));
    return user;
  }

  it("AC7: turning sharing on first says how many files inside are already shared, then saves", async () => {
    const folder = makeFolder({ name: "Contracts", file_count: 3 });
    const patch = `PATCH /api/v1/folders/${folder.id}`;
    const api = stubApi({
      [FOLDERS]: foldersResponse([folder]),
      [LIST]: filesPage([]),
      [`GET /api/v1/folders/${folder.id}/share-impact`]: () =>
        jsonResponse({ file_count: 3, shared_file_count: 2 }),
      [patch]: () => jsonResponse({ ...folder, visible_to_client: true }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFolderMenu("Contracts");
    await user.click(await screen.findByRole("menuitemcheckbox", { name: "Share with client" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(
      await within(dialog).findByText(
        "This shares the folder. 2 of 3 files inside are marked shared. They are visible once every folder above them is shared too.",
      ),
    ).toBeInTheDocument();
    const impact = api.calls.find((c) => c.key.endsWith("/share-impact"));
    expect(new URL(impact?.request.url ?? "").searchParams.get("audience")).toBe("client");
    expect(api.count(patch)).toBe(0); // nothing changed before the confirmation
    await user.click(within(dialog).getByRole("button", { name: "Share with client" }));
    await waitFor(() => {
      expect(api.count(patch)).toBe(1);
    });
    expect(
      await api.calls
        .find((c) => c.key === patch)
        ?.request.clone()
        .json(),
    ).toEqual({
      visible_to_client: true,
    });
  });

  it("AC7: the subs choice asks for the subs impact", async () => {
    const folder = makeFolder({ name: "Photos" });
    const api = stubApi({
      [FOLDERS]: foldersResponse([folder]),
      [LIST]: filesPage([]),
      [`GET /api/v1/folders/${folder.id}/share-impact`]: () =>
        jsonResponse({ file_count: 0, shared_file_count: 0 }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFolderMenu("Photos");
    await user.click(await screen.findByRole("menuitemcheckbox", { name: "Share with subs" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(await within(dialog).findByText(/There are no files inside yet\./)).toBeInTheDocument();
    const impact = api.calls.find((c) => c.key.endsWith("/share-impact"));
    expect(new URL(impact?.request.url ?? "").searchParams.get("audience")).toBe("sub");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(api.calls.some((c) => c.key.startsWith("PATCH"))).toBe(false);
  });

  it("AC7: when the impact check fails, sharing cannot be confirmed until a retry works", async () => {
    const folder = makeFolder({ name: "Photos" });
    const patch = `PATCH /api/v1/folders/${folder.id}`;
    let calls = 0;
    const api = stubApi({
      [FOLDERS]: foldersResponse([folder]),
      [LIST]: filesPage([]),
      [`GET /api/v1/folders/${folder.id}/share-impact`]: () => {
        calls += 1;
        return calls === 1
          ? errorResponse(500, "server_error", "Boom")
          : jsonResponse({ file_count: 1, shared_file_count: 1 });
      },
      [patch]: () => jsonResponse({ ...folder, visible_to_client: true }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFolderMenu("Photos");
    await user.click(await screen.findByRole("menuitemcheckbox", { name: "Share with client" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(await within(dialog).findByText(/Couldn't check the files inside/)).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: "Share with client" })).toBeNull();
    await user.click(within(dialog).getByRole("button", { name: "Try again" }));
    await user.click(await within(dialog).findByRole("button", { name: "Share with client" }));
    await waitFor(() => {
      expect(api.count(patch)).toBe(1);
    });
  });

  it("AC5: turning sharing off needs no confirmation", async () => {
    const folder = makeFolder({ name: "Permits", visible_to_client: true });
    const patch = `PATCH /api/v1/folders/${folder.id}`;
    const api = stubApi({
      [FOLDERS]: foldersResponse([folder]),
      [LIST]: filesPage([]),
      [patch]: () => jsonResponse({ ...folder, visible_to_client: false }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFolderMenu("Permits");
    const item = await screen.findByRole("menuitemcheckbox", { name: "Share with client" });
    expect(item).toBeChecked();
    await user.click(item);
    await waitFor(() => {
      expect(api.count(patch)).toBe(1);
    });
    expect(
      await api.calls
        .find((c) => c.key === patch)
        ?.request.clone()
        .json(),
    ).toEqual({
      visible_to_client: false,
    });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("AC3: Rename saves the new name and a duplicate shows the server's message on the field", async () => {
    const folder = makeFolder({ name: "Old name" });
    const patch = `PATCH /api/v1/folders/${folder.id}`;
    const taken = 'A folder named "Plans" already exists here.';
    let refuse = true;
    const api = stubApi({
      [FOLDERS]: foldersResponse([folder]),
      [LIST]: filesPage([]),
      [patch]: () =>
        refuse
          ? errorResponse(422, "folder_name_taken", taken, {
              details: [{ field: "body.name", code: "folder_name_taken", message: taken }],
            })
          : jsonResponse({ ...folder, name: "Fresh" }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFolderMenu("Old name");
    await user.click(await screen.findByRole("menuitem", { name: "Rename" }));
    const field = await screen.findByLabelText("Folder name");
    expect(field).toHaveValue("Old name");
    await user.clear(field);
    await user.type(field, "Plans");
    await user.click(screen.getByRole("button", { name: "Save name" }));
    expect(await screen.findByText(taken)).toBeInTheDocument();
    refuse = false;
    await user.clear(field);
    await user.type(field, "Fresh");
    await user.click(screen.getByRole("button", { name: "Save name" }));
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith("Folder renamed.");
    });
    expect(api.count(patch)).toBe(2);
  });

  it("AC3: removing a folder that still holds files shows the server's message", async () => {
    const folder = makeFolder({ name: "Full", file_count: 2 });
    const del = `DELETE /api/v1/folders/${folder.id}`;
    stubApi({
      [FOLDERS]: foldersResponse([folder]),
      [LIST]: filesPage([]),
      [del]: () => errorResponse(422, "folder_not_empty", "Move or remove the files first."),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFolderMenu("Full");
    await user.click(await screen.findByRole("menuitem", { name: "Remove" }));
    const dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Remove" }));
    expect(await within(dialog).findByText("Move or remove the files first.")).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("AC3: removing an empty folder confirms and refreshes", async () => {
    const folder = makeFolder({ name: "Temp" });
    const del = `DELETE /api/v1/folders/${folder.id}`;
    const api = stubApi({
      [FOLDERS]: foldersResponse([folder]),
      [LIST]: filesPage([]),
      [del]: () => noContent(),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openFolderMenu("Temp");
    await user.click(await screen.findByRole("menuitem", { name: "Remove" }));
    const dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Remove" }));
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith("Temp removed.");
    });
    expect(api.count(del)).toBe(1);
    await waitFor(() => {
      expect(api.count(FOLDERS)).toBeGreaterThan(1); // the tree was refetched
    });
  });
});
