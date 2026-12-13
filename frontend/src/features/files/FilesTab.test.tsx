import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { vi } from "vitest";
import { errorResponse, noContent, stubApi, type Handler } from "@/test/api";
import { currentOrg, meWith, membership, orgA, signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { DESKTOP_QUERY, TOUCH_QUERY } from "@/lib/useMediaQuery";
import { startDownload } from "./browser";
import { EMPTY_FILES_MESSAGE } from "./FileList";
import type { FileOut } from "./types";
import { putToStorage, StorageUploadError } from "./upload/putToStorage";

vi.mock("./upload/putToStorage", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./upload/putToStorage")>()),
  putToStorage: vi.fn(),
}));
vi.mock("./browser", () => ({ startDownload: vi.fn(), openBlankTab: vi.fn() }));
// PDF.js needs a real browser; the viewer's own tests mock it instead (PdfViewer.test.tsx).
vi.mock("./media/PdfViewer", () => ({ PdfViewer: () => <p>PDF viewer stub</p> }));
// Toasts live in a module-wide store that outlasts a test: assert the calls instead.
vi.mock("sonner", async (importOriginal) => ({
  ...(await importOriginal<typeof import("sonner")>()),
  toast: { success: vi.fn(), error: vi.fn() },
}));

const projectId = "0198f0a0-0000-7000-8000-00000000f001";
const LIST = `GET /api/v1/projects/${projectId}/files`;
const UPLOADS = `POST /api/v1/projects/${projectId}/files/uploads`;
const path = `/projects/${projectId}/files`;

let seq = 0;
function makeFile(overrides: Partial<FileOut> = {}): FileOut {
  seq += 1;
  const id = `0198f0a0-0000-7000-8000-${String(seq).padStart(12, "0")}`;
  return {
    id,
    project_id: projectId,
    folder_id: null,
    name: `file-${String(seq)}.pdf`,
    extension: "pdf",
    kind: "document",
    mime_type: "application/pdf",
    size_bytes: 2_621_440,
    uploaded_by: { id: "0198f0a0-0000-7000-8000-000000000001", name: "Ada Builder" },
    uploaded_at: "2026-12-12T15:04:00Z",
    visible_to_client: false,
    visible_to_subs: false,
    media: { status: "none", thumbnail_url: null, photo_date: null },
    ...overrides,
  };
}

const page = (items: FileOut[], next: string | null = null) =>
  jsonResponse({ items, next_cursor: next });

function pdf(name: string, size = 1000): File {
  const file = new File(["%PDF"], name, { type: "application/pdf" });
  Object.defineProperty(file, "size", { value: size });
  return file;
}

/** Media queries the test wants to match (none: a phone with a mouse-less jsdom). */
function stubMedia(...matching: string[]) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: matching.includes(query),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

/** Tickets for each requested file, in order, numbered from `start`. */
function ticketsHandler(bodies: unknown[] = []): Handler {
  let n = 1;
  return async (request) => {
    const body = (await request.json()) as { files: { name: string }[] };
    bodies.push(body);
    const uploads = body.files.map((f) => {
      const id = `0198f0a0-0000-7000-8000-0000000a${String(n).padStart(4, "0")}`;
      n += 1;
      return {
        file_id: id,
        name: f.name,
        upload: {
          url: `http://localhost:9000/bucket/${id}?X-Amz-Signature=sig`,
          method: "PUT",
          headers: { "Content-Type": "application/pdf" },
          expires_at: "2026-12-12T15:19:00Z",
        },
      };
    });
    return jsonResponse({ uploads }, 201);
  };
}

const mockedPut = vi.mocked(putToStorage);

beforeEach(() => {
  seq = 0;
  mockedPut.mockReset();
  vi.mocked(startDownload).mockReset();
  vi.mocked(toast.success).mockReset();
  vi.mocked(toast.error).mockReset();
  // jsdom matches min-width queries against a 1024 px window: default to a phone.
  stubMedia();
});

describe("Files tab: list (S1-011 AC4, AC12)", () => {
  it("AC12: an empty project shows the empty state with an Upload button", async () => {
    stubApi({ [LIST]: () => page([]) });
    renderRoute(path, signedInAs("field"));
    expect(await screen.findByText(EMPTY_FILES_MESSAGE)).toBeInTheDocument();
    expect(EMPTY_FILES_MESSAGE).toBe("No files yet. Upload plans, permits or photos.");
    expect(screen.getByRole("button", { name: "Upload files" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Files" })).toBeInTheDocument();
  });

  it("AC4: phone cards show name, size, uploader and date in the org's zone, in server order", async () => {
    const newest = makeFile({ name: "Permit.pdf", uploaded_at: "2026-12-12T15:04:00Z" });
    const older = makeFile({
      name: "Site photo.jpg",
      extension: "jpg",
      kind: "image",
      size_bytes: 3_250_000,
      uploaded_by: { id: "u2", name: "Bo Field" },
      uploaded_at: "2026-12-10T09:00:00Z",
    });
    const api = stubApi({ [LIST]: () => page([newest, older]) });
    renderRoute(path, signedInAs("owner"));
    const list = await screen.findByRole("list", { name: "Files" });
    const cards = within(list).getAllByRole("listitem");
    expect(cards).toHaveLength(2);
    const [first, second] = cards as [HTMLElement, HTMLElement];
    expect(within(first).getByRole("button", { name: "Permit.pdf" })).toBeInTheDocument();
    expect(first).toHaveTextContent("2.5 MB");
    expect(first).toHaveTextContent("Ada Builder");
    expect(first).toHaveTextContent(/Dec 12, 2026, 10:04\sAM/);
    expect(second).toHaveTextContent("3.1 MB");
    expect(second).toHaveTextContent("Bo Field");
    // The frame also loads the project (S1-008): pick the list request.
    const request = api.calls.find((call) => call.key === LIST)?.request;
    expect(new URL(request?.url ?? "").searchParams.get("limit")).toBe("50");
    expect(request?.headers.get("X-Organization-Id")).toBe(orgA.id);
  });

  it("AC4: a 255-character name with odd characters is shown as text, truncated, full name in the title", async () => {
    const name = `<img src=x onerror=alert(1)> ${"ü".repeat(222)}.pdf`.slice(0, 255);
    stubApi({ [LIST]: () => page([makeFile({ name })]) });
    renderRoute(path, signedInAs("owner"));
    const button = await screen.findByRole("button", { name });
    expect(button).toHaveAttribute("title", name);
    expect(button).toHaveClass("truncate");
    expect(document.querySelector("img[src='x']")).toBeNull();
  });

  it("AC4: desktop shows a table with Name, Size, Uploaded by and Uploaded columns", async () => {
    stubMedia(DESKTOP_QUERY);
    stubApi({ [LIST]: () => page([makeFile({ name: "Plans.pdf" })]) });
    renderRoute(path, signedInAs("owner"));
    const table = await screen.findByRole("table");
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Name", "Size", "Uploaded by", "Uploaded", "Actions"]);
    expect(within(table).getByRole("button", { name: "Plans.pdf" })).toBeInTheDocument();
    expect(within(table).getAllByRole("row")[1]).toHaveAttribute("draggable", "true");
  });

  it("AC4: search (debounced) and the type filter go to the server and the URL", async () => {
    const api = stubApi({ [LIST]: () => page([makeFile()]) });
    const user = userEvent.setup();
    const { router } = renderRoute(path, signedInAs("owner"));
    await screen.findByRole("list", { name: "Files" });

    await user.type(screen.getByRole("searchbox", { name: "Search files" }), "permit");
    await waitFor(() => {
      expect(router.state.location.search).toMatchObject({ q: "permit" });
    });
    await user.selectOptions(screen.getByRole("combobox", { name: "Type" }), "Images");
    await waitFor(() => {
      expect(router.state.location.search).toMatchObject({ q: "permit", kind: "image" });
    });
    await waitFor(() => {
      const last = api.calls.filter((c) => c.key === LIST).at(-1);
      const params = new URL(last?.request.url ?? "").searchParams;
      expect(params.get("q")).toBe("permit");
      expect(params.get("kind")).toBe("image");
    });
    // Typing does not send one request per keystroke.
    expect(api.count(LIST)).toBeLessThanOrEqual(3);
  });

  it("AC4: no match offers to clear the search", async () => {
    stubApi({
      [LIST]: (request) =>
        new URL(request.url).searchParams.get("q") ? page([]) : page([makeFile()]),
    });
    const user = userEvent.setup();
    const { router } = renderRoute(`${path}?q=nothing`, signedInAs("owner"));
    expect(await screen.findByText("No files match your search.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear search" }));
    await screen.findByRole("list", { name: "Files" });
    expect(router.state.location.search).toEqual({});
    expect(screen.getByRole("searchbox", { name: "Search files" })).toHaveValue("");
  });

  it("loads more files with the cursor", async () => {
    const api = stubApi({
      [LIST]: (request) =>
        new URL(request.url).searchParams.get("cursor") === "c2"
          ? page([makeFile({ name: "Second page.pdf" })])
          : page([makeFile({ name: "First page.pdf" })], "c2"),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "Load more files" }));
    expect(await screen.findByRole("button", { name: "Second page.pdf" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "First page.pdf" })).toBeInTheDocument();
    expect(api.count(LIST)).toBe(2);
    expect(screen.queryByRole("button", { name: "Load more files" })).not.toBeInTheDocument();
  });

  it("shows an error with Try again when the list fails, and a plain message for 404", async () => {
    let fail = true;
    stubApi({
      [LIST]: () => (fail ? new Response("<html>bad gateway</html>", { status: 502 }) : page([])),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    expect(
      await screen.findByText("Couldn't load the files. Check your connection and try again."),
    ).toBeInTheDocument();
    fail = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(EMPTY_FILES_MESSAGE)).toBeInTheDocument();
  });

  it("a project the user can't see reads as not found", async () => {
    stubApi({ [LIST]: () => errorResponse(404, "not_found", "Project not found.") });
    renderRoute(path, signedInAs("field"));
    expect(
      await screen.findByText("This project doesn't exist or you don't have access to it."),
    ).toBeInTheDocument();
  });

  it("AC8: a role without files.manage sees no files and no Upload button", async () => {
    const api = stubApi({ [LIST]: () => page([makeFile()]) });
    renderRoute(path, {
      me: meWith([membership(orgA, "office")], orgA.id),
      currentOrgs: [currentOrg(orgA, "office", ["app.access", "projects.view_all"])],
    });
    expect(await screen.findByText("You don't have access to project files.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /upload/i })).not.toBeInTheDocument();
    expect(api.count(LIST)).toBe(0);
  });
});

describe("Files tab: upload (S1-011 AC1-AC3, AC7, AC11)", () => {
  it("AC1: each file goes straight to storage with its own progress, then appears in the list", async () => {
    const uploaded = makeFile({ name: "Plans.pdf" });
    let listed: FileOut[] = [];
    const releases: (() => void)[] = [];
    mockedPut.mockImplementation(
      (_url, _headers, _body, options) =>
        new Promise<void>((resolve) => {
          options?.onProgress?.(0.42);
          releases.push(resolve);
        }),
    );
    const bodies: unknown[] = [];
    stubApi({
      [LIST]: () => page(listed),
      [UPLOADS]: ticketsHandler(bodies),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0001/complete": () => {
        listed = [uploaded];
        return jsonResponse(uploaded);
      },
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("field"));
    await screen.findByText(EMPTY_FILES_MESSAGE);

    await user.upload(screen.getByLabelText("Choose files to upload"), [pdf("Plans.pdf", 2048)]);

    const bar = await screen.findByRole("progressbar", { name: "Uploading Plans.pdf" });
    expect(bar).toHaveAttribute("aria-valuenow", "42");
    expect(screen.getByText(/Uploading 42%/)).toBeInTheDocument();
    // Nothing is listed while the upload runs (AC2).
    expect(screen.getByText(EMPTY_FILES_MESSAGE)).toBeInTheDocument();

    expect(bodies).toEqual([
      {
        folder_id: null,
        files: [{ name: "Plans.pdf", size_bytes: 2048, declared_type: "application/pdf" }],
      },
    ]);
    expect(mockedPut).toHaveBeenCalledWith(
      "http://localhost:9000/bucket/0198f0a0-0000-7000-8000-0000000a0001?X-Amz-Signature=sig",
      { "Content-Type": "application/pdf" },
      expect.objectContaining({ name: "Plans.pdf" }),
      expect.objectContaining({ signal: expect.any(AbortSignal) as AbortSignal }),
    );

    await act(async () => {
      releases[0]?.();
      await Promise.resolve();
    });
    expect(await screen.findByText(/Uploaded · 2 KB/)).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "Files" });
    expect(within(list).getByRole("button", { name: "Plans.pdf" })).toBeInTheDocument();
    expect(screen.getByText("1 uploaded")).toBeInTheDocument();
  });

  it("AC2: a failed file shows Upload failed with Retry; the other file is unaffected; Retry uploads that file only", async () => {
    mockedPut.mockImplementation((url) =>
      url.includes("a0001") ? Promise.reject(new StorageUploadError("network")) : Promise.resolve(),
    );
    const bodies: unknown[] = [];
    const api = stubApi({
      [LIST]: () => page([]),
      [UPLOADS]: ticketsHandler(bodies),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0002/complete": () =>
        jsonResponse(makeFile({ name: "b.pdf" })),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0003/complete": () =>
        jsonResponse(makeFile({ name: "a.pdf" })),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    await user.upload(screen.getByLabelText("Choose files to upload"), [
      pdf("a.pdf"),
      pdf("b.pdf"),
    ]);

    const uploads = await screen.findByRole("region", { name: "Uploads" });
    expect(await within(uploads).findByText("Upload failed")).toBeInTheDocument();
    expect(
      within(uploads).getByText("The connection dropped. Check your connection and try again."),
    ).toBeInTheDocument();
    expect(await within(uploads).findByText(/Uploaded/)).toBeInTheDocument();
    expect(within(uploads).getAllByRole("button", { name: /^Retry/ })).toHaveLength(1);
    expect(api.count("POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0001/complete")).toBe(0);

    await user.click(within(uploads).getByRole("button", { name: "Retry a.pdf" }));
    await waitFor(() => {
      expect(within(uploads).queryByText("Upload failed")).not.toBeInTheDocument();
    });
    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toMatchObject({
      files: [{ name: "a.pdf" }],
    });
    expect(within(uploads).getByText("2 uploaded")).toBeInTheDocument();
  });

  it("AC2: when complete fails after the PUT, the file is never shown as uploaded", async () => {
    mockedPut.mockResolvedValue(undefined);
    stubApi({
      [LIST]: () => page([]),
      [UPLOADS]: ticketsHandler(),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0001/complete": () =>
        errorResponse(409, "upload_incomplete", "The upload hasn't reached storage."),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    await user.upload(screen.getByLabelText("Choose files to upload"), [pdf("a.pdf")]);
    expect(await screen.findByText("Upload failed")).toBeInTheDocument();
    expect(screen.getByText("The file didn't reach storage. Try again.")).toBeInTheDocument();
    expect(screen.queryByText(/Uploaded/)).not.toBeInTheDocument();
    expect(screen.getByText(EMPTY_FILES_MESSAGE)).toBeInTheDocument();
  });

  it("AC2: an empty-body 503 from the intent request fails the files; nothing goes to storage", async () => {
    stubApi({
      [LIST]: () => page([]),
      [UPLOADS]: () => new Response(null, { status: 503 }),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    await user.upload(screen.getByLabelText("Choose files to upload"), [pdf("a.pdf")]);
    expect(await screen.findByText("Upload failed")).toBeInTheDocument();
    expect(
      screen.getByText("File storage is unavailable right now. Try again in a minute."),
    ).toBeInTheDocument();
    expect(mockedPut).not.toHaveBeenCalled();
  });

  it("AC3: a file over 100 MB or of a refused type is rejected before upload, naming the file", async () => {
    const api = stubApi({ [LIST]: () => page([]) });
    const user = userEvent.setup({ applyAccept: false });
    renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    await user.upload(screen.getByLabelText("Choose files to upload"), [
      pdf("site-plans.pdf", 100 * 1024 * 1024 + 1),
      new File(["MZ"], "setup.exe", { type: "application/x-msdownload" }),
    ]);
    expect(await screen.findByText("site-plans.pdf is larger than 100 MB.")).toBeInTheDocument();
    expect(screen.getByText("setup.exe: this type of file can't be uploaded.")).toBeInTheDocument();
    expect(screen.getAllByText("Can't upload")).toHaveLength(2);
    expect(api.count(UPLOADS)).toBe(0);
    expect(mockedPut).not.toHaveBeenCalled();
  });

  it("AC3: more than 20 files are refused as a batch before upload", async () => {
    const api = stubApi({ [LIST]: () => page([]) });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    const files = Array.from({ length: 21 }, (_, i) => pdf(`page-${String(i)}.pdf`));
    await user.upload(screen.getByLabelText("Choose files to upload"), files);
    expect(
      await screen.findByText("You can upload up to 20 files at a time. You chose 21."),
    ).toBeInTheDocument();
    expect(api.count(UPLOADS)).toBe(0);
  });

  it("AC3: the server's per-file refusal is shown in plain words, never its raw text", async () => {
    stubApi({
      [LIST]: () => page([]),
      [UPLOADS]: () =>
        errorResponse(422, "validation_error", "Some files can't be uploaded.", {
          details: [
            {
              field: "body.files.0.declared_type",
              code: "declared_type_mismatch",
              message: "RAW SERVER TEXT",
            },
          ],
        }),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    await user.upload(screen.getByLabelText("Choose files to upload"), [pdf("odd.pdf")]);
    expect(await screen.findByText("odd.pdf doesn't look like a .pdf file.")).toBeInTheDocument();
    expect(screen.queryByText(/RAW SERVER TEXT/)).not.toBeInTheDocument();
  });

  it("AC7: two files with the same name are both uploaded (two intents in one batch)", async () => {
    mockedPut.mockResolvedValue(undefined);
    const bodies: unknown[] = [];
    stubApi({
      [LIST]: () => page([]),
      [UPLOADS]: ticketsHandler(bodies),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0001/complete": () =>
        jsonResponse(makeFile({ name: "plan.pdf" })),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0002/complete": () =>
        jsonResponse(makeFile({ name: "plan.pdf" })),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    await user.upload(screen.getByLabelText("Choose files to upload"), [
      pdf("plan.pdf"),
      pdf("plan.pdf"),
    ]);
    expect(await screen.findByText("2 uploaded")).toBeInTheDocument();
    expect(bodies[0]).toMatchObject({
      files: [{ name: "plan.pdf" }, { name: "plan.pdf" }],
    });
  });

  it("AC1: desktop drag and drop uploads the dropped files; a dragged file row is ignored", async () => {
    stubMedia(DESKTOP_QUERY);
    mockedPut.mockResolvedValue(undefined);
    const api = stubApi({
      [LIST]: () => page([]),
      [UPLOADS]: ticketsHandler(),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0001/complete": () =>
        jsonResponse(makeFile({ name: "dropped.pdf" })),
    });
    renderRoute(path, signedInAs("owner"));
    const section = (await screen.findByRole("heading", { level: 2, name: "Files" })).closest(
      "section",
    );
    if (!section) throw new Error("no section");
    const { fireEvent } = await import("@testing-library/react");
    const rowDrag = { dataTransfer: { types: ["application/x-bm-file-id", "Files"], files: [] } };
    fireEvent.drop(section, rowDrag);
    expect(api.count(UPLOADS)).toBe(0);

    const drag = { dataTransfer: { types: ["Files"], files: [pdf("dropped.pdf")] } };
    fireEvent.dragEnter(section, drag);
    expect(screen.getByText("Drop files to upload")).toBeInTheDocument();
    fireEvent.drop(section, drag);
    expect(screen.queryByText("Drop files to upload")).not.toBeInTheDocument();
    expect(await screen.findByText("1 uploaded")).toBeInTheDocument();
  });

  it("AC11: on a phone the Upload button floats within thumb reach and offers camera and library", async () => {
    stubMedia(TOUCH_QUERY);
    stubApi({ [LIST]: () => page([makeFile()]) });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("field"));
    await screen.findByRole("list", { name: "Files" });
    const upload = screen.getByRole("button", { name: "Upload" });
    expect(upload).toHaveClass("fixed", "bottom-[max(1rem,env(safe-area-inset-bottom))]", "h-14");
    expect(upload).toHaveClass("md:static");

    const camera = screen.getByLabelText<HTMLInputElement>("Take a photo to upload");
    expect(camera).toHaveAttribute("capture", "environment");
    expect(camera).toHaveAttribute("accept", "image/*");
    const library = screen.getByLabelText<HTMLInputElement>("Choose photos to upload");
    expect(library).not.toHaveAttribute("capture");
    expect(library).toHaveAttribute("multiple");

    const cameraClick = vi.spyOn(camera, "click").mockImplementation(() => undefined);
    const libraryClick = vi.spyOn(library, "click").mockImplementation(() => undefined);
    await user.click(upload);
    await user.click(await screen.findByRole("menuitem", { name: "Take photo" }));
    expect(cameraClick).toHaveBeenCalledTimes(1);
    await user.click(upload);
    await user.click(await screen.findByRole("menuitem", { name: "Choose from library" }));
    expect(libraryClick).toHaveBeenCalledTimes(1);
    await user.click(upload);
    expect(await screen.findByRole("menuitem", { name: "Choose files" })).toBeInTheDocument();
  });

  it("AC11: a typical 3 MB phone photo uploads and is listed", async () => {
    stubMedia(TOUCH_QUERY);
    const photo = makeFile({
      name: "IMG_0042.HEIC",
      extension: "heic",
      kind: "image",
      size_bytes: 3 * 1024 * 1024,
    });
    let listed: FileOut[] = [];
    mockedPut.mockResolvedValue(undefined);
    stubApi({
      [LIST]: () => page(listed),
      [UPLOADS]: ticketsHandler(),
      "POST /api/v1/files/0198f0a0-0000-7000-8000-0000000a0001/complete": () => {
        listed = [photo];
        return jsonResponse(photo);
      },
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("field"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    const file = new File(["x"], "IMG_0042.HEIC", { type: "image/heic" });
    Object.defineProperty(file, "size", { value: 3 * 1024 * 1024 });
    await user.upload(screen.getByLabelText("Take a photo to upload"), file);
    const list = await screen.findByRole("list", { name: "Files" });
    expect(within(list).getByRole("button", { name: "IMG_0042.HEIC" })).toBeInTheDocument();
    expect(within(list).getAllByRole("listitem")[0]).toHaveTextContent("3 MB");
  });

  it("asks before leaving the project while files upload", async () => {
    mockedPut.mockImplementation(() => new Promise<void>(() => undefined));
    stubApi({ [LIST]: () => page([]), [UPLOADS]: ticketsHandler() });
    const confirm = vi.fn(() => false);
    vi.stubGlobal("confirm", confirm);
    const user = userEvent.setup();
    const { router } = renderRoute(path, signedInAs("owner"));
    await screen.findByText(EMPTY_FILES_MESSAGE);
    await user.upload(screen.getByLabelText("Choose files to upload"), [pdf("a.pdf")]);
    await screen.findByRole("progressbar");

    // A filter change stays on the page without asking.
    await user.selectOptions(screen.getByRole("combobox", { name: "Type" }), "Documents");
    await waitFor(() => {
      expect(router.state.location.search).toMatchObject({ kind: "document" });
    });
    expect(confirm).not.toHaveBeenCalled();

    await user.click(screen.getByRole("link", { name: "Overview" }));
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(router.state.location.pathname).toBe(path);
    expect(screen.getByRole("progressbar")).toBeInTheDocument();
  });
});

describe("Files tab: open, download, rename, remove (S1-011 AC5, AC6)", () => {
  async function openMenu(fileName: string) {
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: `Actions for ${fileName}` }));
    return user;
  }

  it("AC5: Download asks for a short-lived attachment link and hands it to the browser", async () => {
    const file = makeFile({ name: "Permit.pdf" });
    const api = stubApi({
      [LIST]: () => page([file]),
      [`GET /api/v1/files/${file.id}/download-link`]: () =>
        jsonResponse({ url: "http://localhost:9000/signed", expires_at: "2026-12-12T15:09:00Z" }),
    });
    renderRoute(path, signedInAs("field"));
    const user = await openMenu("Permit.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Download" }));
    await waitFor(() => {
      expect(startDownload).toHaveBeenCalledWith("http://localhost:9000/signed");
    });
    const call = api.calls.find((c) => c.key.endsWith("/download-link"));
    expect(new URL(call?.request.url ?? "").searchParams.get("inline")).toBe("false");
  });

  it("AC5: a link refused with 404 shows a message and downloads nothing", async () => {
    const file = makeFile({ name: "Gone.pdf" });
    stubApi({
      [LIST]: () => page([file]),
      [`GET /api/v1/files/${file.id}/download-link`]: () =>
        errorResponse(404, "not_found", "File not found."),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openMenu("Gone.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Download" }));
    await waitFor(() => {
      expect(toast.error).toHaveBeenCalledWith("This file no longer exists. Refresh the list.");
    });
    expect(startDownload).not.toHaveBeenCalled();
  });

  it("S1-013 AC3: tapping a file opens it in the viewer with Download and Close", async () => {
    const file = makeFile({ name: "Plans.pdf" });
    const api = stubApi({
      [LIST]: () => page([file]),
      [`GET /api/v1/files/${file.id}/view`]: () =>
        jsonResponse({
          file,
          preview_url: null,
          pdf_url: "http://localhost:9000/plans-inline",
          download_url: "http://localhost:9000/plans-download",
        }),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "Plans.pdf" }));
    const viewer = await screen.findByRole("dialog", { name: "Plans.pdf" });
    expect(await within(viewer).findByText("PDF viewer stub")).toBeInTheDocument();
    expect(api.count(`GET /api/v1/files/${file.id}/view`)).toBe(1);
    await user.click(within(viewer).getByRole("button", { name: "Download" }));
    expect(startDownload).toHaveBeenCalledWith("http://localhost:9000/plans-download");
    await user.click(within(viewer).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("S1-013 AC3: a failed open says so and can be retried", async () => {
    const file = makeFile({ name: "Plans.pdf" });
    let fail = true;
    stubApi({
      [LIST]: () => page([file]),
      [`GET /api/v1/files/${file.id}/view`]: () =>
        fail
          ? errorResponse(503, "storage_unavailable", "x")
          : jsonResponse({
              file,
              preview_url: null,
              pdf_url: "http://localhost:9000/plans-inline",
              download_url: "http://localhost:9000/plans-download",
            }),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "Plans.pdf" }));
    const viewer = await screen.findByRole("dialog", { name: "Plans.pdf" });
    expect(await within(viewer).findByRole("alert")).toHaveTextContent(
      "Couldn't open this file. Check your connection and try again.",
    );
    fail = false;
    await user.click(within(viewer).getByRole("button", { name: "Try again" }));
    expect(await within(viewer).findByText("PDF viewer stub")).toBeInTheDocument();
  });

  it("AC6: Rename sends the new name and refreshes the list", async () => {
    const file = makeFile({ name: "old.pdf" });
    let name = "old.pdf";
    const api = stubApi({
      [LIST]: () => page([{ ...file, name }]),
      [`PATCH /api/v1/files/${file.id}`]: async (request) => {
        name = ((await request.json()) as { name: string }).name;
        return jsonResponse({ ...file, name });
      },
    });
    renderRoute(path, signedInAs("project_manager"));
    const user = await openMenu("old.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Rename" }));
    const dialog = await screen.findByRole("dialog", { name: "Rename file" });
    const input = within(dialog).getByLabelText("File name");
    expect(input).toHaveValue("old.pdf");
    await user.clear(input);
    await user.click(within(dialog).getByRole("button", { name: "Save name" }));
    expect(await within(dialog).findByText("A file needs a name.")).toBeInTheDocument();
    expect(api.count(`PATCH /api/v1/files/${file.id}`)).toBe(0);

    await user.type(input, "Permit 2026.pdf");
    await user.click(within(dialog).getByRole("button", { name: "Save name" }));
    expect(await screen.findByRole("button", { name: "Permit 2026.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith("File renamed.");
  });

  it("AC6: a failed rename keeps the dialog open with a plain message", async () => {
    const file = makeFile({ name: "old.pdf" });
    stubApi({
      [LIST]: () => page([file]),
      [`PATCH /api/v1/files/${file.id}`]: () => new Response(null, { status: 500 }),
    });
    renderRoute(path, signedInAs("owner"));
    const user = await openMenu("old.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Rename" }));
    const dialog = await screen.findByRole("dialog", { name: "Rename file" });
    await user.type(within(dialog).getByLabelText("File name"), "x");
    await user.click(within(dialog).getByRole("button", { name: "Save name" }));
    expect(
      await within(dialog).findByText(
        "Couldn't rename the file. Check your connection and try again.",
      ),
    ).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
  });

  it("AC6: Remove asks first, then removes the file from the list", async () => {
    const file = makeFile({ name: "draft.pdf" });
    let removed = false;
    const api = stubApi({
      [LIST]: () => page(removed ? [] : [file]),
      [`DELETE /api/v1/files/${file.id}`]: () => {
        removed = true;
        return noContent();
      },
    });
    renderRoute(path, signedInAs("office"));
    const user = await openMenu("draft.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Remove" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Remove draft.pdf?" });
    expect(dialog).toHaveTextContent("You can ask support to recover it.");
    expect(api.count(`DELETE /api/v1/files/${file.id}`)).toBe(0);
    await user.click(within(dialog).getByRole("button", { name: "Remove" }));
    expect(await screen.findByText(EMPTY_FILES_MESSAGE)).toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith("draft.pdf removed.");
    expect(api.count(`DELETE /api/v1/files/${file.id}`)).toBe(1);
  });

  it("AC6: Cancel keeps the file; a failed removal says so and never shows success", async () => {
    const file = makeFile({ name: "draft.pdf" });
    const api = stubApi({
      [LIST]: () => page([file]),
      [`DELETE /api/v1/files/${file.id}`]: () => new Response("oops", { status: 500 }),
    });
    renderRoute(path, signedInAs("owner"));
    let user = await openMenu("draft.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Remove" }));
    let dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });
    expect(api.count(`DELETE /api/v1/files/${file.id}`)).toBe(0);

    user = await openMenu("draft.pdf");
    await user.click(await screen.findByRole("menuitem", { name: "Remove" }));
    dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Remove" }));
    expect(
      await within(dialog).findByText(
        "Couldn't remove the file. Check your connection and try again.",
      ),
    ).toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
    // Still listed (behind the open dialog).
    expect(screen.getByRole("button", { name: "draft.pdf", hidden: true })).toBeInTheDocument();
  });
});
