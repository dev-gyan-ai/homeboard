import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { makeFile } from "../folders/testFixtures";
import { putToStorage } from "../upload/putToStorage";
import {
  makeFolder,
  makeImage,
  makePhoto,
  path,
  projectId,
  resetFixtures,
  stubMedia,
} from "./mediaFixtures";
import { todayIn } from "./photoDays";

vi.mock("../upload/putToStorage", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../upload/putToStorage")>()),
  putToStorage: vi.fn(),
}));
vi.mock("../browser", () => ({ startDownload: vi.fn(), openBlankTab: vi.fn() }));

const PHOTOS = `GET /api/v1/projects/${projectId}/photos`;
const FOLDERS = `GET /api/v1/projects/${projectId}/folders`;
const photosPath = `${path}?view=photos`;
const orgZone = "America/New_York";

const photoPage = (items: unknown[], next: string | null = null) =>
  jsonResponse({ items, next_cursor: next });

function dayOffset(days: number): string {
  return todayIn(orgZone, new Date(Date.now() + days * 86_400_000));
}

beforeEach(() => {
  resetFixtures();
  vi.mocked(putToStorage).mockReset();
  stubMedia();
});

describe("Photos view (S1-013 AC4, AC5, AC11)", () => {
  it("AC4: groups photos under date headings, newest day first, in a 3-column grid on a phone", async () => {
    const today = makeImage("today.jpg");
    const yesterday = makeImage("yesterday.jpg");
    const older = makeImage("older.jpg");
    stubApi({
      [PHOTOS]: () =>
        photoPage([
          makePhoto(today, dayOffset(0)),
          makePhoto(yesterday, dayOffset(-1)),
          makePhoto(older, "2026-06-01"),
        ]),
      [FOLDERS]: () => jsonResponse([]),
    });
    renderRoute(photosPath, signedInAs("owner"));
    const headings = await screen.findAllByRole("heading", { level: 3 });
    expect(headings.map((h) => h.textContent)).toEqual(["Today", "Yesterday", "Jun 1, 2026"]);
    const first = screen.getByRole("region", { name: "Today" });
    expect(within(first).getByRole("button", { name: "today.jpg" })).toBeInTheDocument();
    const grid = within(first).getByRole("list");
    expect(grid.className).toContain("grid-cols-3");
    expect(grid.className).toMatch(/sm:grid-cols-4/);
    // thumbnails carry the file name as alt text and a signed link (AC5, AC12)
    const img = within(first).getByRole("img", { name: "today.jpg" });
    expect(img).toHaveAttribute("src", expect.stringContaining(`/thumb/${today.id}.jpg`));
    expect(img).toHaveAttribute("loading", "lazy");
  });

  it("AC5: loads the next page only when the end of the grid scrolls into view", async () => {
    const callbacks: IntersectionObserverCallback[] = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(callback: IntersectionObserverCallback) {
          callbacks.push(callback);
        }
        observe() {}
        disconnect() {}
        unobserve() {}
      },
    );
    const first = Array.from({ length: 3 }, (_, i) =>
      makePhoto(makeImage(`p${String(i)}.jpg`), "2026-06-02"),
    );
    const second = [makePhoto(makeImage("later.jpg"), "2026-06-01")];
    const api = stubApi({
      [PHOTOS]: (request) =>
        new URL(request.url).searchParams.get("cursor") === "c1"
          ? photoPage(second)
          : photoPage(first, "c1"),
      [FOLDERS]: () => jsonResponse([]),
    });
    renderRoute(photosPath, signedInAs("owner"));
    await screen.findByRole("button", { name: "p0.jpg" });
    expect(api.count(PHOTOS)).toBe(1);
    expect(
      new URL(api.calls.find((c) => c.key === PHOTOS)?.request.url ?? "").searchParams.get("limit"),
    ).toBe("60");
    expect(screen.queryByRole("button", { name: "later.jpg" })).not.toBeInTheDocument();
    await waitFor(() => {
      expect(callbacks.length).toBeGreaterThan(0);
    });
    act(() => {
      for (const callback of callbacks) {
        callback(
          [{ isIntersecting: true } as IntersectionObserverEntry],
          {} as IntersectionObserver,
        );
      }
    });
    expect(await screen.findByRole("button", { name: "later.jpg" })).toBeInTheDocument();
    expect(api.count(PHOTOS)).toBe(2);
  });

  it("AC4: a folder filter limits the grid to one folder", async () => {
    const folder = makeFolder({ name: "Progress" });
    const inside = makeImage("inside.jpg");
    const outside = makeImage("outside.jpg");
    const api = stubApi({
      [PHOTOS]: (request) =>
        new URL(request.url).searchParams.get("folder_id") === folder.id
          ? photoPage([makePhoto(inside, "2026-06-02")])
          : photoPage([makePhoto(inside, "2026-06-02"), makePhoto(outside, "2026-06-02")]),
      [FOLDERS]: () => jsonResponse([folder]),
    });
    const user = userEvent.setup();
    renderRoute(photosPath, signedInAs("owner"));
    await screen.findByRole("button", { name: "outside.jpg" });
    await user.selectOptions(await screen.findByRole("combobox", { name: "Folder" }), folder.id);
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "outside.jpg" })).not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "inside.jpg" })).toBeInTheDocument();
    const last = api.calls.filter((c) => c.key === PHOTOS).at(-1);
    expect(new URL(last?.request.url ?? "").searchParams.get("folder_id")).toBe(folder.id);
  });

  it("AC11: no photos shows the invitation and the camera button", async () => {
    stubApi({ [PHOTOS]: () => photoPage([]), [FOLDERS]: () => jsonResponse([]) });
    renderRoute(photosPath, signedInAs("owner"));
    expect(await screen.findByText("No photos yet. Take the first one.")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Take photo" }).length).toBeGreaterThan(0);
  });

  it("AC11: an empty folder says so", async () => {
    const folder = makeFolder({ name: "Progress" });
    stubApi({ [PHOTOS]: () => photoPage([]), [FOLDERS]: () => jsonResponse([folder]) });
    renderRoute(`${photosPath}&folder=${folder.id}`, signedInAs("owner"));
    expect(await screen.findByText("No photos in this folder")).toBeInTheDocument();
  });

  it("AC1: a pending thumbnail is a placeholder, and the list is refetched while any is pending", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const pending = makeImage("new.jpg", {
        media: { status: "pending", thumbnail_url: null, photo_date: null },
      });
      let ready = false;
      const api = stubApi({
        [PHOTOS]: () =>
          photoPage([
            makePhoto(ready ? makeImage("new.jpg", { id: pending.id }) : pending, "2026-06-02"),
          ]),
        [FOLDERS]: () => jsonResponse([]),
      });
      renderRoute(photosPath, signedInAs("owner"));
      const button = await screen.findByRole("button", { name: "new.jpg" });
      expect(within(button).queryByRole("img")).not.toBeInTheDocument(); // placeholder, still tappable
      expect(button.querySelector('[data-thumb="pending"]')).not.toBeNull();
      ready = true;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5100);
      });
      await waitFor(() => {
        expect(
          within(screen.getByRole("button", { name: "new.jpg" })).getByRole("img"),
        ).toBeInTheDocument();
      });
      expect(api.count(PHOTOS)).toBeGreaterThanOrEqual(2);
      const calls = api.count(PHOTOS);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(11_000);
      });
      expect(api.count(PHOTOS)).toBe(calls); // nothing pending any more: polling stopped
    } finally {
      vi.useRealTimers();
    }
  });

  it("AC1: a failed thumbnail shows the icon and 'No preview', and the photo still opens", async () => {
    const failed = makeImage("odd.heic", {
      media: { status: "failed", thumbnail_url: null, photo_date: null },
    });
    stubApi({
      [PHOTOS]: () => photoPage([makePhoto(failed, "2026-06-02")]),
      [FOLDERS]: () => jsonResponse([]),
    });
    renderRoute(photosPath, signedInAs("owner"));
    const button = await screen.findByRole("button", { name: "odd.heic" });
    expect(within(button).getByText("No preview")).toBeInTheDocument();
  });

  it("AC1: an expired thumbnail link refetches the list once, then falls back to the icon", async () => {
    const photo = makeImage("a.jpg");
    const api = stubApi({
      [PHOTOS]: () => photoPage([makePhoto(photo, "2026-06-02")]),
      [FOLDERS]: () => jsonResponse([]),
    });
    renderRoute(photosPath, signedInAs("owner"));
    const img = await screen.findByRole("img", { name: "a.jpg" });
    fireEvent.error(img);
    await waitFor(() => {
      expect(api.count(PHOTOS)).toBe(2);
    });
    fireEvent.error(await screen.findByRole("img", { name: "a.jpg" }));
    expect(await screen.findByText("No preview")).toBeInTheDocument();
    expect(api.count(PHOTOS)).toBe(2);
  });
});

describe("Take photo (S1-013 AC6)", () => {
  it("opens the camera input and uploads with the S1-011 rules; the grid refreshes", async () => {
    let photos = [] as ReturnType<typeof makePhoto>[];
    const created = makeImage("IMG_001.jpg");
    const api = stubApi({
      [PHOTOS]: () => photoPage(photos),
      [FOLDERS]: () => jsonResponse([]),
      [`POST /api/v1/projects/${projectId}/files/uploads`]: () =>
        jsonResponse(
          {
            uploads: [
              {
                file_id: created.id,
                name: "IMG_001.jpg",
                upload: {
                  url: `http://localhost:9000/bucket/${created.id}?X-Amz-Signature=sig`,
                  method: "PUT",
                  headers: { "Content-Type": "image/jpeg" },
                  expires_at: "2026-12-12T15:19:00Z",
                },
              },
            ],
          },
          201,
        ),
      [`POST /api/v1/files/${created.id}/complete`]: () => {
        photos = [makePhoto(created, dayOffset(0))];
        return jsonResponse(created);
      },
      [`GET /api/v1/projects/${projectId}/files`]: () =>
        jsonResponse({ items: [], next_cursor: null }),
    });
    vi.mocked(putToStorage).mockResolvedValue(undefined);
    renderRoute(photosPath, signedInAs("owner"));
    await screen.findByText("No photos yet. Take the first one.");
    const input = screen.getByTestId("photos-camera");
    expect(input).toHaveAttribute("accept", "image/*");
    expect(input).toHaveAttribute("capture", "environment");
    expect(input).toHaveAttribute("type", "file");
    const clicked = vi.spyOn(input as HTMLInputElement, "click");
    const user = userEvent.setup();
    await user.click(screen.getAllByRole("button", { name: "Take photo" })[0] as HTMLElement);
    expect(clicked).toHaveBeenCalled();

    const file = new File([new Uint8Array(1200)], "IMG_001.jpg", { type: "image/jpeg" });
    await user.upload(input, file);
    const button = await screen.findByRole("button", { name: "IMG_001.jpg" });
    expect(button).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Today" })).toBeInTheDocument();
    expect(api.count(`POST /api/v1/projects/${projectId}/files/uploads`)).toBe(1);
    expect(putToStorage).toHaveBeenCalledTimes(1);
  });

  it("uploads into the folder being viewed", async () => {
    const folder = makeFolder({ name: "Progress" });
    const bodies: { folder_id: string | null }[] = [];
    stubApi({
      [PHOTOS]: () =>
        photoPage([makePhoto(makeFile({ name: "x.jpg", kind: "image" }), "2026-06-02")]),
      [FOLDERS]: () => jsonResponse([folder]),
      [`POST /api/v1/projects/${projectId}/files/uploads`]: async (request) => {
        bodies.push((await request.json()) as { folder_id: string | null });
        return jsonResponse({ detail: "x" }, 500);
      },
    });
    renderRoute(`${photosPath}&folder=${folder.id}`, signedInAs("owner"));
    const input = await screen.findByTestId("photos-camera");
    const user = userEvent.setup();
    await user.upload(input, new File(["x"], "IMG_002.jpg", { type: "image/jpeg" }));
    await waitFor(() => {
      expect(bodies).toHaveLength(1);
    });
    expect(bodies[0]?.folder_id).toBe(folder.id);
  });
});
