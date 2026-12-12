import { vi } from "vitest";
import { ApiError } from "@/api/errors";
import type { UploadTicket } from "../api";
import { StorageUploadError } from "./putToStorage";
import { UploadEngine, type UploadEngineDeps } from "./uploadEngine";
import type { UploadItem } from "./uploadQueue";

const PROJECT = "0198f0a0-0000-7000-8000-00000000f001";

function pdf(name: string, size = 10): File {
  const file = new File(["x"], name, { type: "application/pdf" });
  Object.defineProperty(file, "size", { value: size });
  return file;
}

let ticketSeq = 0;
function ticketFor(file: File): UploadTicket {
  ticketSeq += 1;
  return {
    file_id: `file-${String(ticketSeq)}`,
    name: file.name,
    upload: {
      url: `http://storage.test/${String(ticketSeq)}`,
      method: "PUT",
      headers: { "Content-Type": "application/pdf" },
      expires_at: "2026-12-12T12:15:00Z",
    },
  };
}

type Deferred = { resolve: () => void; reject: (err: unknown) => void };

/** An engine whose PUTs stay open until the test settles them. */
function setup(overrides: Partial<UploadEngineDeps> = {}) {
  let items: UploadItem[] = [];
  const puts = new Map<string, Deferred & { progress: (f: number) => void; signal: AbortSignal }>();
  const deps: UploadEngineDeps = {
    requestTickets: vi.fn((_project: string, _folder: string | undefined, files: readonly File[]) =>
      Promise.resolve(files.map(ticketFor)),
    ),
    put: vi.fn(
      (ticket: UploadTicket, _file: File, onProgress: (f: number) => void, signal: AbortSignal) =>
        new Promise<void>((resolve, reject) => {
          puts.set(ticket.upload.url, { resolve, reject, progress: onProgress, signal });
          signal.addEventListener("abort", () => {
            reject(new StorageUploadError("aborted"));
          });
        }),
    ),
    complete: vi.fn(() => Promise.resolve({})),
    onChange: (next) => {
      items = next;
    },
    onUploaded: vi.fn(),
    ...overrides,
  };
  const engine = new UploadEngine(deps);
  const byName = (name: string) => {
    const item = items.find((i) => i.name === name);
    if (!item) throw new Error(`no item ${name}`);
    return item;
  };
  const put = (n: number) => {
    const entry = puts.get(`http://storage.test/${String(n)}`);
    if (!entry) throw new Error(`PUT ${String(n)} not started`);
    return entry;
  };
  return { engine, deps, items: () => items, byName, put, puts };
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

beforeEach(() => {
  ticketSeq = 0;
});

describe("upload engine (S1-011 AC1-AC3)", () => {
  it("asks for one upload per batch, PUTs, completes, then reports the project", async () => {
    const t = setup();
    t.engine.enqueue([pdf("a.pdf"), pdf("b.pdf")], { projectId: PROJECT, folderId: undefined });
    expect(t.items().map((i) => i.status)).toEqual(["queued", "queued"]);
    await flush();
    expect(t.deps.requestTickets).toHaveBeenCalledTimes(1);
    expect(t.byName("a.pdf").status).toBe("uploading");

    t.put(1).progress(0.4);
    expect(t.byName("a.pdf").progress).toBe(0.4);
    t.put(1).resolve();
    await flush();
    expect(t.deps.complete).toHaveBeenCalledWith("file-1");
    expect(t.byName("a.pdf").status).toBe("done");
    expect(t.deps.onUploaded).toHaveBeenCalledWith(PROJECT);
    expect(t.byName("b.pdf").status).toBe("uploading");
  });

  it("runs at most three PUTs at a time", async () => {
    const t = setup();
    const files = ["1", "2", "3", "4", "5"].map((n) => pdf(`${n}.pdf`));
    t.engine.enqueue(files, { projectId: PROJECT });
    await flush();
    expect(t.puts.size).toBe(3);
    expect(t.byName("4.pdf").status).toBe("queued");
    t.put(2).resolve();
    await flush();
    expect(t.puts.size).toBe(4);
    expect(t.byName("4.pdf").status).toBe("uploading");
  });

  it("a failed PUT fails that file only; it is never marked done or completed", async () => {
    const t = setup();
    t.engine.enqueue([pdf("a.pdf"), pdf("b.pdf")], { projectId: PROJECT });
    await flush();
    t.put(1).reject(new StorageUploadError("network"));
    t.put(2).resolve();
    await flush();
    expect(t.byName("a.pdf")).toMatchObject({
      status: "failed",
      message: "The connection dropped. Check your connection and try again.",
    });
    expect(t.byName("b.pdf").status).toBe("done");
    expect(t.deps.complete).toHaveBeenCalledTimes(1);
    expect(t.deps.complete).toHaveBeenCalledWith("file-2");
  });

  it("storage refusing the PUT (403) is a failure, not success", async () => {
    const t = setup();
    t.engine.enqueue([pdf("a.pdf")], { projectId: PROJECT });
    await flush();
    t.put(1).reject(new StorageUploadError("rejected", 403));
    await flush();
    expect(t.byName("a.pdf").status).toBe("failed");
    expect(t.deps.complete).not.toHaveBeenCalled();
    expect(t.deps.onUploaded).not.toHaveBeenCalled();
  });

  it.each([
    [
      new ApiError({ status: 409, code: "upload_incomplete", message: "x", body: null }),
      "The file didn't reach storage. Try again.",
    ],
    [
      new ApiError({ status: 422, code: "upload_size_mismatch", message: "x", body: null }),
      "The file changed while uploading. Try again.",
    ],
    [
      new ApiError({ status: 503, code: "storage_unavailable", message: "x", body: null }),
      "File storage is unavailable right now. Try again in a minute.",
    ],
  ])("a failed complete (%s) fails the file with plain words", async (error, message) => {
    const t = setup({ complete: vi.fn(() => Promise.reject(error)) });
    t.engine.enqueue([pdf("a.pdf")], { projectId: PROJECT });
    await flush();
    t.put(1).resolve();
    await flush();
    expect(t.byName("a.pdf")).toMatchObject({ status: "failed", message });
    expect(t.deps.onUploaded).not.toHaveBeenCalled();
  });

  it("Retry asks for a new upload for that file only and finishes it", async () => {
    const t = setup();
    t.engine.enqueue([pdf("a.pdf"), pdf("b.pdf")], { projectId: PROJECT, folderId: "f1" });
    await flush();
    t.put(1).reject(new StorageUploadError("network"));
    t.put(2).resolve();
    await flush();
    t.engine.retry(t.byName("a.pdf").id);
    expect(t.byName("a.pdf").status).toBe("queued");
    await flush();
    expect(t.deps.requestTickets).toHaveBeenCalledTimes(2);
    expect(t.deps.requestTickets).toHaveBeenLastCalledWith(PROJECT, "f1", [
      expect.objectContaining({ name: "a.pdf" }),
    ]);
    t.put(3).resolve();
    await flush();
    expect(t.byName("a.pdf").status).toBe("done");
    expect(t.deps.complete).toHaveBeenLastCalledWith("file-3");
    // A second retry of a finished file does nothing.
    t.engine.retry(t.byName("a.pdf").id);
    expect(t.deps.requestTickets).toHaveBeenCalledTimes(2);
  });

  it("Retry only applies to failed files (no double start while uploading)", async () => {
    const t = setup();
    t.engine.enqueue([pdf("a.pdf")], { projectId: PROJECT });
    await flush();
    t.engine.retry(t.byName("a.pdf").id);
    await flush();
    expect(t.deps.requestTickets).toHaveBeenCalledTimes(1);
    expect(t.deps.put).toHaveBeenCalledTimes(1);
  });

  it("refuses more than 20 files before any request", () => {
    const t = setup();
    const files = Array.from({ length: 21 }, (_, i) => pdf(`${String(i)}.pdf`));
    expect(t.engine.enqueue(files, { projectId: PROJECT })).toBe(
      "You can upload up to 20 files at a time. You chose 21.",
    );
    expect(t.items()).toEqual([]);
    expect(t.deps.requestTickets).not.toHaveBeenCalled();
  });

  it("refuses a bad file on the screen and uploads the rest of the batch", async () => {
    const t = setup();
    const big = pdf("site-photos.pdf", 100 * 1024 * 1024 + 1);
    const exe = new File(["x"], "setup.exe", { type: "application/x-msdownload" });
    t.engine.enqueue([big, exe, pdf("ok.pdf")], { projectId: PROJECT });
    expect(t.byName("site-photos.pdf")).toMatchObject({
      status: "rejected",
      message: "site-photos.pdf is larger than 100 MB.",
    });
    expect(t.byName("setup.exe")).toMatchObject({
      status: "rejected",
      message: "setup.exe: this type of file can't be uploaded.",
    });
    await flush();
    expect(t.deps.requestTickets).toHaveBeenCalledWith(PROJECT, undefined, [
      expect.objectContaining({ name: "ok.pdf" }),
    ]);
  });

  it("a server 422 names the refused files; the others can be retried", async () => {
    const refusal = new ApiError({
      status: 422,
      code: "validation_error",
      message: "Some files can't be uploaded.",
      body: {
        error: {
          code: "validation_error",
          message: "Some files can't be uploaded.",
          details: [{ field: "body.files.1.size_bytes", code: "file_too_large", message: "raw" }],
        },
      },
    });
    const t = setup({ requestTickets: vi.fn(() => Promise.reject(refusal)) });
    t.engine.enqueue([pdf("a.pdf"), pdf("b.pdf")], { projectId: PROJECT });
    await flush();
    expect(t.byName("b.pdf")).toMatchObject({
      status: "rejected",
      message: "b.pdf is larger than 100 MB.",
    });
    expect(t.byName("a.pdf")).toMatchObject({
      status: "failed",
      message: "Another file in this batch was refused. Try again.",
    });
    expect(t.deps.put).not.toHaveBeenCalled();
  });

  it("a failed intent request fails the batch's files with Retry, nothing is PUT", async () => {
    const outage = new ApiError({
      status: 503,
      code: "storage_unavailable",
      message: "x",
      body: null,
    });
    const t = setup({ requestTickets: vi.fn(() => Promise.reject(outage)) });
    t.engine.enqueue([pdf("a.pdf"), pdf("b.pdf")], { projectId: PROJECT });
    await flush();
    expect(t.items().map((i) => i.status)).toEqual(["failed", "failed"]);
    expect(t.deps.put).not.toHaveBeenCalled();
  });

  it("Cancel stops a running upload and starts the next", async () => {
    const t = setup({ concurrency: 1 });
    t.engine.enqueue([pdf("a.pdf"), pdf("b.pdf")], { projectId: PROJECT });
    await flush();
    const signal = t.put(1).signal;
    t.engine.cancel(t.byName("a.pdf").id);
    expect(signal.aborted).toBe(true);
    await flush();
    expect(t.items().map((i) => i.name)).toEqual(["b.pdf"]);
    expect(t.byName("b.pdf").status).toBe("uploading");
    expect(t.deps.complete).not.toHaveBeenCalled();
  });

  it("dispose aborts every upload and publishes nothing more", async () => {
    const t = setup();
    t.engine.enqueue([pdf("a.pdf")], { projectId: PROJECT });
    await flush();
    const signal = t.put(1).signal;
    const before = t.items();
    t.engine.dispose();
    expect(signal.aborted).toBe(true);
    await flush();
    expect(t.items()).toBe(before);
    expect(t.deps.complete).not.toHaveBeenCalled();
  });

  it("Clear finished drops done and refused files, keeps failed ones", async () => {
    const t = setup();
    t.engine.enqueue([pdf("a.pdf"), pdf("b.pdf"), new File(["x"], "x.exe")], {
      projectId: PROJECT,
    });
    await flush();
    t.put(1).resolve();
    t.put(2).reject(new StorageUploadError("network"));
    await flush();
    t.engine.clearFinished();
    expect(t.items().map((i) => i.name)).toEqual(["b.pdf"]);
  });
});
