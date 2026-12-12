import { vi } from "vitest";
import { putToStorage, StorageUploadError } from "./putToStorage";

/** A stand-in XMLHttpRequest that records what was sent and lets the test drive events. */
class FakeXhr {
  static last: FakeXhr | undefined;
  method = "";
  url = "";
  headers: Record<string, string> = {};
  body: unknown;
  status = 0;
  aborted = false;
  upload: { onprogress: ((event: ProgressEvent) => void) | null } = { onprogress: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;

  constructor() {
    FakeXhr.last = this;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value;
  }
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  progress(loaded: number, total: number) {
    this.upload.onprogress?.({ lengthComputable: true, loaded, total } as ProgressEvent);
  }
  respond(status: number) {
    this.status = status;
    this.onload?.();
  }
}

function xhr(): FakeXhr {
  if (!FakeXhr.last) throw new Error("no XHR was created");
  return FakeXhr.last;
}

const URL_WITH_SIGNATURE =
  "http://localhost:9000/bucket/org/a/project/b/files/c/original?X-Amz-Signature=secret";
const body = new Blob(["%PDF-1.4"], { type: "application/pdf" });

beforeEach(() => {
  FakeXhr.last = undefined;
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
});

describe("putToStorage: the direct PUT to storage (S1-011 AC1, AC2)", () => {
  it("PUTs the raw file to the presigned URL with exactly the signed headers", async () => {
    const done = putToStorage(
      URL_WITH_SIGNATURE,
      { "Content-Type": "application/pdf", "Content-Length": "8", Host: "evil" },
      body,
    );
    const request = xhr();
    expect(request.method).toBe("PUT");
    expect(request.url).toBe(URL_WITH_SIGNATURE);
    // Content-Length and Host are the browser's to set; nothing else is added.
    expect(request.headers).toEqual({ "Content-Type": "application/pdf" });
    expect(request.body).toBe(body);
    request.respond(200);
    await expect(done).resolves.toBeUndefined();
  });

  it("reports progress as a fraction and 1 when storage accepts the file", async () => {
    const onProgress = vi.fn();
    const done = putToStorage(URL_WITH_SIGNATURE, {}, body, { onProgress });
    xhr().progress(25, 100);
    xhr().progress(100, 100);
    xhr().respond(204);
    await done;
    expect(onProgress.mock.calls.map(([fraction]: unknown[]) => fraction)).toEqual([0.25, 1, 1]);
  });

  it.each([403, 400, 500, 0])("a %d response is a failure, never success", async (status) => {
    const done = putToStorage(URL_WITH_SIGNATURE, {}, body);
    xhr().respond(status);
    const error = await done.catch((err: unknown) => err);
    expect(error).toBeInstanceOf(StorageUploadError);
    expect(error).toMatchObject({ reason: "rejected", status });
    // The message never carries the signed URL (errors can reach logs).
    expect((error as Error).message).not.toContain("X-Amz");
    expect((error as Error).message).not.toContain("localhost");
  });

  it("a network error is a failure", async () => {
    const done = putToStorage(URL_WITH_SIGNATURE, {}, body);
    xhr().onerror?.();
    await expect(done).rejects.toMatchObject({ reason: "network" });
  });

  it("an abort signal stops the request", async () => {
    const controller = new AbortController();
    const done = putToStorage(URL_WITH_SIGNATURE, {}, body, { signal: controller.signal });
    controller.abort();
    await expect(done).rejects.toMatchObject({ reason: "aborted" });
    expect(xhr().aborted).toBe(true);
  });

  it("an already aborted signal sends nothing", async () => {
    const controller = new AbortController();
    controller.abort();
    await expect(
      putToStorage(URL_WITH_SIGNATURE, {}, body, { signal: controller.signal }),
    ).rejects.toMatchObject({ reason: "aborted" });
    expect(FakeXhr.last).toBeUndefined();
  });

  it("a stalled upload times out; progress keeps it alive", async () => {
    vi.useFakeTimers();
    try {
      const done = putToStorage(URL_WITH_SIGNATURE, {}, body, { stallTimeoutMs: 1000 });
      const settled = done.catch((err: unknown) => err);
      vi.advanceTimersByTime(900);
      xhr().progress(10, 100);
      vi.advanceTimersByTime(900);
      expect(xhr().aborted).toBe(false);
      vi.advanceTimersByTime(200);
      await expect(settled).resolves.toMatchObject({ reason: "timeout" });
      expect(xhr().aborted).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("settles once: a late load after an abort changes nothing", async () => {
    const controller = new AbortController();
    const done = putToStorage(URL_WITH_SIGNATURE, {}, body, { signal: controller.signal });
    controller.abort();
    xhr().respond(200);
    await expect(done).rejects.toMatchObject({ reason: "aborted" });
  });
});
