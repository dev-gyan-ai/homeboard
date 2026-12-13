import { screen, waitFor } from "@testing-library/react";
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
  makeFolder,
  path,
  projectId,
  resetFixtures,
  sampleTree,
  stubMedia,
} from "./testFixtures";

vi.mock("../browser", () => ({ startDownload: vi.fn(), openBlankTab: vi.fn() }));
vi.mock("sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const CREATE = `POST /api/v1/projects/${projectId}/folders`;

beforeEach(() => {
  resetFixtures();
  vi.mocked(toast.success).mockReset();
  stubMedia();
});

describe("New folder (S1-012 AC2, AC11)", () => {
  it("creates a folder at the top level with the keyboard's Done key", async () => {
    const created = makeFolder({ name: "Drawings" });
    const api = stubApi({
      [FOLDERS]: foldersResponse([]),
      [LIST]: filesPage([]),
      [CREATE]: () => jsonResponse(created, 201),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "New folder" }));
    const field = await screen.findByLabelText("Folder name");
    expect(field).toHaveAttribute("enterkeyhint", "done");
    await user.type(field, "  Drawings {Enter}");
    await waitFor(() => {
      expect(api.count(CREATE)).toBe(1);
    });
    expect(
      await api.calls
        .find((c) => c.key === CREATE)
        ?.request.clone()
        .json(),
    ).toEqual({
      name: "Drawings",
      parent_id: null,
    });
    await waitFor(() => {
      expect(toast.success).toHaveBeenCalledWith("Folder Drawings created.");
    });
    expect(screen.queryByLabelText("Folder name")).not.toBeInTheDocument();
  });

  it("creates inside the open folder", async () => {
    const { plans, all } = sampleTree();
    const api = stubApi({
      [FOLDERS]: foldersResponse(all),
      [LIST]: filesPage([]),
      [CREATE]: () => jsonResponse(makeFolder({ name: "Markups", parent_id: plans.id }), 201),
    });
    const user = userEvent.setup();
    renderRoute(`${path}?folder=${plans.id}`, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "New folder" }));
    expect(await screen.findByText("Inside Plans.")).toBeInTheDocument();
    await user.type(await screen.findByLabelText("Folder name"), "Markups");
    await user.click(screen.getByRole("button", { name: "Create folder" }));
    await waitFor(() => {
      expect(api.count(CREATE)).toBe(1);
    });
    expect(
      await api.calls
        .find((c) => c.key === CREATE)
        ?.request.clone()
        .json(),
    ).toEqual({
      name: "Markups",
      parent_id: plans.id,
    });
  });

  it("checks the name before asking the server", async () => {
    const api = stubApi({ [FOLDERS]: foldersResponse([]), [LIST]: filesPage([]) });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "New folder" }));
    await user.click(await screen.findByRole("button", { name: "Create folder" }));
    expect(await screen.findByText("A folder needs a name.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Folder name"), "x".repeat(81));
    await user.click(screen.getByRole("button", { name: "Create folder" }));
    expect(await screen.findByText("The name is longer than 80 characters.")).toBeInTheDocument();
    expect(api.count(CREATE)).toBe(0);
  });

  it("shows the server's message when the name is taken, on the field", async () => {
    const message = 'A folder named "Plans" already exists here.';
    stubApi({
      [FOLDERS]: foldersResponse([]),
      [LIST]: filesPage([]),
      [CREATE]: () =>
        errorResponse(422, "folder_name_taken", message, {
          details: [{ field: "body.name", code: "folder_name_taken", message }],
        }),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "New folder" }));
    await user.type(await screen.findByLabelText("Folder name"), "plans");
    await user.click(screen.getByRole("button", { name: "Create folder" }));
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.getByLabelText("Folder name")).toHaveAttribute("aria-invalid", "true");
    expect(toast.success).not.toHaveBeenCalled();
  });
});
