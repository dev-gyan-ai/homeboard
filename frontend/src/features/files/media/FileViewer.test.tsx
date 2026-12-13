import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { stubApi } from "@/test/api";
import { signedInAs } from "@/test/orgs";
import { jsonResponse, renderRoute } from "@/test/render";
import { startDownload } from "../browser";
import { makeFile } from "../folders/testFixtures";
import { LIST, makeImage, path, resetFixtures, stubMedia, viewOf } from "./mediaFixtures";

vi.mock("../browser", () => ({ startDownload: vi.fn(), openBlankTab: vi.fn() }));
vi.mock("./PdfViewer", () => ({ PdfViewer: () => <p>PDF viewer stub</p> }));

const page = (items: unknown[]) => jsonResponse({ items, next_cursor: null });
const pointer = { pointerId: 1, pointerType: "touch" };

beforeEach(() => {
  resetFixtures();
  vi.mocked(startDownload).mockReset();
  stubMedia();
  // jsdom has no pointer capture
  Element.prototype.setPointerCapture = vi.fn();
  Element.prototype.releasePointerCapture = vi.fn();
  Element.prototype.hasPointerCapture = vi.fn(() => false);
});

function setup() {
  const a = makeImage("a.jpg");
  const b = makeImage("b.jpg");
  const c = makeImage("c.jpg");
  const pdf = makeFile({ name: "Plans.pdf" });
  const byId = new Map([a, b, c].map((f) => [f.id, f]));
  const api = stubApi({
    [LIST]: () => page([a, b, c, pdf]),
    ...Object.fromEntries(
      [a, b, c].map((f) => [`GET /api/v1/files/${f.id}/view`, () => viewOf(byId.get(f.id) ?? f)]),
    ),
  });
  return { a, b, c, pdf, api };
}

describe("File viewer: images (S1-013 AC3, AC10, AC12)", () => {
  it("AC3: opens a larger preview with Previous, Next and a counter across the folder's images", async () => {
    const { a, b, c, api } = setup();
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "b.jpg" }));
    const viewer = await screen.findByRole("dialog", { name: "b.jpg" });
    const image = await within(viewer).findByRole("img", { name: "b.jpg" });
    expect(image).toHaveAttribute("src", `http://localhost:9000/preview/${b.id}.jpg`);
    expect(within(viewer).getByText("2 of 3")).toBeInTheDocument(); // the PDF is not counted

    await user.click(within(viewer).getByRole("button", { name: "Next" }));
    expect(await within(viewer).findByRole("img", { name: "c.jpg" })).toBeInTheDocument();
    expect(within(viewer).getByRole("button", { name: "Next" })).toBeDisabled();
    await user.click(within(viewer).getByRole("button", { name: "Previous" }));
    await user.click(await within(viewer).findByRole("button", { name: "Previous" }));
    expect(await within(viewer).findByRole("img", { name: "a.jpg" })).toBeInTheDocument();
    expect(within(viewer).getByRole("button", { name: "Previous" })).toBeDisabled();
    expect(api.count(`GET /api/v1/files/${a.id}/view`)).toBe(1);
    expect(api.count(`GET /api/v1/files/${c.id}/view`)).toBe(1);
  });

  it("AC3: arrow keys page on a desktop keyboard", async () => {
    setup();
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "a.jpg" }));
    const viewer = await screen.findByRole("dialog", { name: "a.jpg" });
    await within(viewer).findByRole("img", { name: "a.jpg" });
    await user.keyboard("{ArrowRight}");
    expect(await within(viewer).findByRole("img", { name: "b.jpg" })).toBeInTheDocument();
    await user.keyboard("{ArrowLeft}");
    expect(await within(viewer).findByRole("img", { name: "a.jpg" })).toBeInTheDocument();
  });

  it("AC3, AC12: Escape closes it and focus returns to the photo that opened it", async () => {
    setup();
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    const opener = await screen.findByRole("button", { name: "b.jpg" });
    await user.click(opener);
    await screen.findByRole("dialog", { name: "b.jpg" });
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "b.jpg" })).toHaveFocus();
    });
  });

  it("AC3: Close and a tap on the dark area both close it; Download uses the signed link", async () => {
    const { b } = setup();
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "b.jpg" }));
    let viewer = await screen.findByRole("dialog", { name: "b.jpg" });
    await within(viewer).findByRole("img", { name: "b.jpg" });
    await user.click(within(viewer).getByRole("button", { name: "Download" }));
    expect(startDownload).toHaveBeenCalledWith(`http://localhost:9000/download/${b.id}`);
    await user.click(within(viewer).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(await screen.findByRole("button", { name: "b.jpg" }));
    viewer = await screen.findByRole("dialog", { name: "b.jpg" });
    fireEvent.click(await within(viewer).findByTestId("image-stage"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("AC10: swiping left and right pages; the end of a swipe does not close the viewer", async () => {
    setup();
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "b.jpg" }));
    const viewer = await screen.findByRole("dialog", { name: "b.jpg" });
    const stage = await within(viewer).findByTestId("image-stage");
    fireEvent.pointerDown(stage, { ...pointer, clientX: 300, clientY: 200 });
    fireEvent.pointerUp(stage, { ...pointer, clientX: 100, clientY: 210 });
    fireEvent.click(stage);
    expect(await within(viewer).findByRole("img", { name: "c.jpg" })).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    const next = await within(viewer).findByTestId("image-stage");
    fireEvent.pointerDown(next, { ...pointer, clientX: 100, clientY: 200 });
    fireEvent.pointerUp(next, { ...pointer, clientX: 300, clientY: 190 });
    expect(await within(viewer).findByRole("img", { name: "b.jpg" })).toBeInTheDocument();
  });

  it("AC10: Close, Download and paging are 44 px targets and there are zoom buttons", async () => {
    setup();
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "b.jpg" }));
    const viewer = await screen.findByRole("dialog", { name: "b.jpg" });
    await within(viewer).findByRole("img", { name: "b.jpg" });
    for (const name of ["Close", "Download", "Previous", "Next", "Zoom in", "Zoom out"]) {
      const button = within(viewer).getByRole("button", { name });
      expect(button.className).toMatch(/\b(h-11|size-11)\b/);
    }
    const image = within(viewer).getByRole("img", { name: "b.jpg" });
    await user.click(within(viewer).getByRole("button", { name: "Zoom in" }));
    expect(image.style.transform).toContain("scale(1.5)");
    await user.click(within(viewer).getByRole("button", { name: "Zoom out" }));
    expect(image.style.transform).toContain("scale(1)");
  });

  it("AC12: the viewer traps focus: Tab stays inside the dialog and every control is reachable", async () => {
    setup();
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "b.jpg" }));
    const viewer = await screen.findByRole("dialog", { name: "b.jpg" });
    await within(viewer).findByRole("img", { name: "b.jpg" });
    const seen = new Set<string>();
    for (let i = 0; i < 12; i += 1) {
      await user.tab();
      expect(viewer).toContainElement(document.activeElement as HTMLElement);
      seen.add(
        document.activeElement?.textContent ||
          document.activeElement?.getAttribute("aria-label") ||
          "",
      );
    }
    for (const name of ["Previous", "Next", "Download", "Close", "Zoom in", "Zoom out"]) {
      expect([...seen].some((s) => s.includes(name))).toBe(true);
    }
  });

  it("AC3: an image with no preview yet says so and can still be downloaded", async () => {
    const a = makeImage("a.jpg");
    stubApi({
      [LIST]: () => page([a]),
      [`GET /api/v1/files/${a.id}/view`]: () => viewOf(a, { preview_url: null }),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "a.jpg" }));
    const viewer = await screen.findByRole("dialog", { name: "a.jpg" });
    expect(await within(viewer).findByText(/Preview not ready yet/)).toBeInTheDocument();
    expect(within(viewer).getByRole("button", { name: "Download" })).toBeEnabled();
  });
});

describe("File viewer: PDFs and other types (S1-013 AC3)", () => {
  it("opens a PDF in the PDF viewer with Download, and no Previous/Next", async () => {
    const pdf = makeFile({ name: "Plans.pdf" });
    stubApi({
      [LIST]: () => page([pdf]),
      [`GET /api/v1/files/${pdf.id}/view`]: () =>
        viewOf(pdf, { pdf_url: "http://localhost:9000/pdf-inline" }),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "Plans.pdf" }));
    const viewer = await screen.findByRole("dialog", { name: "Plans.pdf" });
    expect(await within(viewer).findByText("PDF viewer stub")).toBeInTheDocument();
    expect(within(viewer).queryByRole("button", { name: "Next" })).not.toBeInTheDocument();
    expect(within(viewer).getByRole("button", { name: "Download" })).toBeEnabled();
  });

  it("shows an icon, the facts and Download for any other type", async () => {
    const zip = makeFile({
      name: "Drawings.zip",
      extension: "zip",
      kind: "other",
      mime_type: "application/zip",
      size_bytes: 5 * 1024 * 1024,
    });
    stubApi({
      [LIST]: () => page([zip]),
      [`GET /api/v1/files/${zip.id}/view`]: () => viewOf(zip),
    });
    const user = userEvent.setup();
    renderRoute(path, signedInAs("owner"));
    await user.click(await screen.findByRole("button", { name: "Drawings.zip" }));
    const viewer = await screen.findByRole("dialog", { name: "Drawings.zip" });
    expect(await within(viewer).findByText("ZIP · 5 MB")).toBeInTheDocument();
    expect(within(viewer).getByText("This type of file can't be previewed.")).toBeInTheDocument();
    await user.click(within(viewer).getByRole("button", { name: "Download" }));
    expect(startDownload).toHaveBeenCalledWith(`http://localhost:9000/download/${zip.id}`);
  });
});
