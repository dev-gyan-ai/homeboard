import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  MaximizeIcon,
  ZoomInIcon,
  ZoomOutIcon,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { usePinchZoom } from "./usePinchZoom";

type LoadState =
  { status: "loading" } | { status: "error" } | { status: "ready"; doc: PDFDocumentProxy };

const ZOOM_STEP = 1.25;
/** The page is drawn at up to this many device pixels per CSS pixel, so zooming stays crisp. */
const MAX_PIXEL_RATIO = 2;

/**
 * Reads a PDF in the app (S1-013 AC3): one page at a time with Previous/Next, zoom -/+ and
 * "Fit width", pinch to zoom and swipe to turn the page. PDF.js and its worker load only when a
 * PDF is opened (a lazy chunk, same-origin, no eval).
 */
export function PdfViewer({ url, name }: { url: string; name: string }) {
  const [load, setLoad] = useState<LoadState>({ status: "loading" });
  const [page, setPage] = useState(1);
  const [renderFailed, setRenderFailed] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const pages = load.status === "ready" ? load.doc.numPages : 0;
  const { transform, bind, reset, zoomBy } = usePinchZoom({
    onSwipe: (direction) => {
      setPage((p) =>
        Math.min(Math.max(p + (direction === "left" ? 1 : -1), 1), Math.max(pages, 1)),
      );
    },
  });

  useEffect(() => {
    const run: { cancelled: boolean; task: PDFDocumentLoadingTask | null } = {
      cancelled: false,
      task: null,
    };
    void (async () => {
      try {
        const [pdfjs, worker] = await Promise.all([
          import("pdfjs-dist"),
          import("pdfjs-dist/build/pdf.worker.min.mjs?url"),
        ]);
        pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
        run.task = pdfjs.getDocument({ url });
        const doc = await run.task.promise;
        if (run.cancelled) return;
        setLoad({ status: "ready", doc });
      } catch {
        if (!run.cancelled) setLoad({ status: "error" });
      }
    })();
    return () => {
      run.cancelled = true;
      if (run.task) void run.task.destroy();
    };
  }, [url]);

  useEffect(() => {
    if (load.status !== "ready") return;
    const target = canvas.current;
    const width = stage.current?.clientWidth ?? 0;
    if (!target) return;
    const run: { cancelled: boolean; task: RenderTask | null } = { cancelled: false, task: null };
    const isCancelled = () => run.cancelled;
    void (async () => {
      try {
        const pdfPage = await load.doc.getPage(page);
        if (run.cancelled) return;
        const base = pdfPage.getViewport({ scale: 1 });
        const fit = width > 0 ? width / base.width : 1;
        const ratio = Math.min(globalThis.devicePixelRatio || 1, MAX_PIXEL_RATIO);
        const viewport = pdfPage.getViewport({ scale: fit * ratio });
        target.width = Math.floor(viewport.width);
        target.height = Math.floor(viewport.height);
        target.style.width = `${String(Math.floor(viewport.width / ratio))}px`;
        target.style.height = `${String(Math.floor(viewport.height / ratio))}px`;
        run.task = pdfPage.render({ canvas: target, viewport });
        await run.task.promise;
        if (!isCancelled()) setRenderFailed(false);
      } catch (error: unknown) {
        // A superseded render is cancelled on purpose; anything else is a real failure.
        const cancelledOnPurpose =
          error instanceof Error && error.name === "RenderingCancelledException";
        if (!run.cancelled && !cancelledOnPurpose) setRenderFailed(true);
      }
    })();
    return () => {
      run.cancelled = true;
      run.task?.cancel();
    };
  }, [load, page]);

  const goTo = (next: number) => {
    setPage(Math.min(Math.max(next, 1), Math.max(pages, 1)));
    reset();
  };

  if (load.status === "error") {
    return (
      <p role="alert" className="p-6 text-center text-white">
        Couldn&apos;t open this PDF. Use Download to read it.
      </p>
    );
  }
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div
        ref={stage}
        className="flex min-h-0 flex-1 touch-none items-start justify-center overflow-hidden"
        aria-label={`${name}, page ${String(page)}`}
        {...bind}
      >
        {load.status === "loading" ? (
          <p role="status" className="p-6 text-white">
            Loading PDF…
          </p>
        ) : null}
        <canvas
          ref={canvas}
          aria-label={`Page ${String(page)} of ${name}`}
          role="img"
          className="max-w-none bg-white"
          style={{
            transform: `translate(${String(transform.x)}px, ${String(transform.y)}px) scale(${String(transform.scale)})`,
            transformOrigin: "top center",
            display: load.status === "ready" ? "block" : "none",
          }}
        />
        {renderFailed ? (
          <p role="alert" className="p-6 text-white">
            Couldn&apos;t draw this page. Use Download to read it.
          </p>
        ) : null}
      </div>
      <div
        role="group"
        aria-label="PDF controls"
        className="flex flex-wrap items-center justify-center gap-2 p-2 text-white"
      >
        <Button
          type="button"
          variant="secondary"
          className="size-11"
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => {
            goTo(page - 1);
          }}
        >
          <ChevronLeftIcon aria-hidden="true" />
        </Button>
        <span aria-live="polite" className="min-w-24 text-center text-sm">
          {pages > 0 ? `Page ${String(page)} of ${String(pages)}` : "Page …"}
        </span>
        <Button
          type="button"
          variant="secondary"
          className="size-11"
          aria-label="Next page"
          disabled={pages === 0 || page >= pages}
          onClick={() => {
            goTo(page + 1);
          }}
        >
          <ChevronRightIcon aria-hidden="true" />
        </Button>
        <Button
          type="button"
          variant="secondary"
          className="size-11"
          aria-label="Zoom out"
          onClick={() => {
            zoomBy(1 / ZOOM_STEP);
          }}
        >
          <ZoomOutIcon aria-hidden="true" />
        </Button>
        <Button
          type="button"
          variant="secondary"
          className="size-11"
          aria-label="Zoom in"
          onClick={() => {
            zoomBy(ZOOM_STEP);
          }}
        >
          <ZoomInIcon aria-hidden="true" />
        </Button>
        <Button
          type="button"
          variant="secondary"
          className="size-11"
          aria-label="Fit width"
          onClick={reset}
        >
          <MaximizeIcon aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
