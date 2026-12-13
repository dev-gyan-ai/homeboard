import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { PdfViewer } from "./PdfViewer";

const rendered: number[] = [];
const destroy = vi.fn(() => Promise.resolve());
const getDocument = vi.fn();

vi.mock("pdfjs-dist", () => ({
  GlobalWorkerOptions: {},
  getDocument: (options: unknown) => getDocument(options) as unknown,
}));
vi.mock("pdfjs-dist/build/pdf.worker.min.mjs?url", () => ({ default: "/worker.js" }));

function fakeDocument(pages: number) {
  return {
    destroy,
    promise: Promise.resolve({
      numPages: pages,
      getPage: (n: number) =>
        Promise.resolve({
          getViewport: ({ scale }: { scale: number }) => ({
            width: 600 * scale,
            height: 800 * scale,
          }),
          render: () => {
            rendered.push(n);
            return { promise: Promise.resolve(), cancel: vi.fn() };
          },
        }),
    }),
  };
}

beforeEach(() => {
  rendered.length = 0;
  destroy.mockClear();
  getDocument.mockReset();
  Element.prototype.setPointerCapture = vi.fn();
  Element.prototype.releasePointerCapture = vi.fn();
  Element.prototype.hasPointerCapture = vi.fn(() => false);
});

describe("PDF viewer (S1-013 AC3)", () => {
  it("loads the signed link lazily, shows page 1 and pages with Previous/Next", async () => {
    getDocument.mockReturnValue(fakeDocument(3));
    const user = userEvent.setup();
    render(<PdfViewer url="http://localhost:9000/plans" name="Plans.pdf" />);
    expect(await screen.findByText("Page 1 of 3")).toBeInTheDocument();
    expect(getDocument).toHaveBeenCalledWith({ url: "http://localhost:9000/plans" });
    await waitFor(() => {
      expect(rendered).toEqual([1]);
    });
    const previous = screen.getByRole("button", { name: "Previous page" });
    expect(previous).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("Page 2 of 3")).toBeInTheDocument();
    await waitFor(() => {
      expect(rendered).toEqual([1, 2]);
    });
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(await screen.findByText("Page 3 of 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Previous page" }));
    expect(await screen.findByText("Page 2 of 3")).toBeInTheDocument();
  });

  it("zooms with the buttons and fits the width again", async () => {
    getDocument.mockReturnValue(fakeDocument(1));
    const user = userEvent.setup();
    render(<PdfViewer url="http://localhost:9000/plans" name="Plans.pdf" />);
    const page = await screen.findByRole("img", { name: "Page 1 of Plans.pdf" });
    expect(page.style.transform).toContain("scale(1)");
    await user.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(page.style.transform).toContain("scale(1.25)");
    await user.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(page.style.transform).toContain("scale(1.5625)");
    await user.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(page.style.transform).toContain("scale(1.25)");
    await user.click(screen.getByRole("button", { name: "Fit width" }));
    expect(page.style.transform).toContain("scale(1)");
  });

  it("every control is a 44 px target", async () => {
    getDocument.mockReturnValue(fakeDocument(2));
    render(<PdfViewer url="http://localhost:9000/plans" name="Plans.pdf" />);
    await screen.findByText("Page 1 of 2");
    for (const name of ["Previous page", "Next page", "Zoom in", "Zoom out", "Fit width"]) {
      expect(screen.getByRole("button", { name }).className).toContain("size-11");
    }
  });

  it("says so when the PDF can't be opened, and releases the document on close", async () => {
    getDocument.mockReturnValue({
      destroy,
      promise: Promise.reject(new Error("bad pdf")),
    });
    const { unmount } = render(<PdfViewer url="http://localhost:9000/bad" name="Bad.pdf" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't open this PDF");
    unmount();
    expect(destroy).toHaveBeenCalled();
  });
});
