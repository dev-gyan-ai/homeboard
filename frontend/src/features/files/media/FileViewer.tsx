import {
  ChevronLeftIcon,
  ChevronRightIcon,
  DownloadIcon,
  XIcon,
  ZoomInIcon,
  ZoomOutIcon,
} from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { useState, type KeyboardEvent, type PointerEvent } from "react";
import { ApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { formatBytes } from "@/lib/format";
import { startDownload } from "../browser";
import type { FileOut } from "../types";
import { useFileView, type FileView } from "./api";
import { FileTypeIcon } from "./FileThumb";
import { PdfViewer } from "./PdfViewer";
import { usePinchZoom, type SwipeDirection } from "./usePinchZoom";

const ZOOM_STEP = 1.5;
/** A press that moved less than this (px) is a tap, not the end of a swipe. */
const TAP_SLOP = 10;

type Props = {
  file: FileOut;
  /** The list the file was opened from; images among them can be paged through. */
  siblings: readonly FileOut[];
  onClose: () => void;
  /** Where focus goes when the viewer closes. */
  restoreFocus: () => void;
};

/**
 * The full-screen file viewer (S1-013 AC3, AC10, AC12): images with Previous/Next across the
 * images of the list they came from, swipe and pinch-zoom; PDFs with paging and zoom; any other
 * type as an icon. Download, Close and paging sit in a bottom bar within thumb reach (44 px
 * targets). A Radix Dialog gives the focus trap, Escape and aria roles.
 */
export function FileViewer({ file, siblings, onClose, restoreFocus }: Props) {
  const images = file.kind === "image" ? siblings.filter((f) => f.kind === "image") : [];
  const list = images.some((f) => f.id === file.id) ? images : [file];
  const [currentId, setCurrentId] = useState(file.id);
  const found = list.findIndex((f) => f.id === currentId);
  const index = found < 0 ? 0 : found;
  const current = list[index] ?? file;
  const isImage = current.kind === "image";
  const view = useFileView(current.id);
  const go = (offset: number) => {
    const next = list[index + offset];
    if (next) setCurrentId(next.id);
  };
  const swipe = (direction: SwipeDirection) => {
    go(direction === "left" ? 1 : -1);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!isImage || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "ArrowLeft") go(-1);
    else if (event.key === "ArrowRight") go(1);
    else return;
    event.preventDefault();
  };

  return (
    <DialogPrimitive.Root
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          onKeyDown={onKeyDown}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            restoreFocus();
          }}
          className="fixed inset-0 z-50 flex flex-col bg-black text-white outline-none"
        >
          <header className="flex min-h-12 items-center gap-3 px-4 py-2">
            <DialogPrimitive.Title className="min-w-0 flex-1 truncate text-base font-medium">
              {current.name}
            </DialogPrimitive.Title>
            {list.length > 1 ? (
              <span className="shrink-0 text-sm text-white/80" aria-live="polite">
                {`${String(index + 1)} of ${String(list.length)}`}
              </span>
            ) : null}
          </header>
          <ViewerBody
            key={current.id}
            file={current}
            view={view.data}
            pending={view.isPending}
            error={view.error}
            onRetry={() => void view.refetch()}
            onSwipe={swipe}
            onBackdrop={onClose}
          />
          <ViewerBar
            canPage={isImage && list.length > 1}
            hasPrevious={index > 0}
            hasNext={index < list.length - 1}
            onPrevious={() => {
              go(-1);
            }}
            onNext={() => {
              go(1);
            }}
            downloadUrl={view.data?.download_url}
          />
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

function ViewerBody({
  file,
  view,
  pending,
  error,
  onRetry,
  onSwipe,
  onBackdrop,
}: {
  file: FileOut;
  view: FileView | undefined;
  pending: boolean;
  error: unknown;
  onRetry: () => void;
  onSwipe: (direction: SwipeDirection) => void;
  onBackdrop: () => void;
}) {
  if (pending) {
    return (
      <p role="status" className="flex flex-1 items-center justify-center text-white/80">
        Loading…
      </p>
    );
  }
  if (!view) {
    const gone = error instanceof ApiError && error.status === 404;
    return (
      <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-3 p-6">
        <p>
          {gone
            ? "This file no longer exists. Close the viewer and refresh the list."
            : "Couldn't open this file. Check your connection and try again."}
        </p>
        {gone ? null : (
          <Button type="button" variant="secondary" className="h-11" onClick={onRetry}>
            Try again
          </Button>
        )}
      </div>
    );
  }
  if (file.kind === "image") {
    return view.preview_url ? (
      <ImageStage
        url={view.preview_url}
        name={file.name}
        onSwipe={onSwipe}
        onBackdrop={onBackdrop}
      />
    ) : (
      <FallbackBody file={file} note="Preview not ready yet. You can still download the photo." />
    );
  }
  if (view.pdf_url) return <PdfViewer url={view.pdf_url} name={file.name} />;
  return <FallbackBody file={file} />;
}

function FallbackBody({ file, note }: { file: FileOut; note?: string }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
      <FileTypeIcon file={file} className="size-20 text-white/70" />
      <p className="max-w-full break-words text-lg font-medium">{file.name}</p>
      <p className="text-sm text-white/80">
        {file.extension.toUpperCase()} · {formatBytes(file.size_bytes)}
      </p>
      <p className="text-sm text-white/80">{note ?? "This type of file can't be previewed."}</p>
    </div>
  );
}

function ImageStage({
  url,
  name,
  onSwipe,
  onBackdrop,
}: {
  url: string;
  name: string;
  onSwipe: (direction: SwipeDirection) => void;
  onBackdrop: () => void;
}) {
  const { transform, bind, zoomBy } = usePinchZoom({ onSwipe });
  const [downX, setDownX] = useState<number | null>(null);
  return (
    <>
      <div
        {...bind}
        data-testid="image-stage"
        className="flex min-h-0 flex-1 touch-none items-center justify-center overflow-hidden"
        onPointerDown={(event: PointerEvent<HTMLDivElement>) => {
          setDownX(event.clientX);
          bind.onPointerDown(event);
        }}
        onClick={(event) => {
          // A tap on the dark area closes; the end of a swipe or pan must not.
          const moved = downX === null ? 0 : Math.abs(event.clientX - downX);
          if (event.target === event.currentTarget && moved < TAP_SLOP && transform.scale === 1) {
            onBackdrop();
          }
        }}
      >
        <img
          src={url}
          alt={name}
          draggable={false}
          className="max-h-full max-w-full object-contain select-none"
          style={{
            transform: `translate(${String(transform.x)}px, ${String(transform.y)}px) scale(${String(transform.scale)})`,
          }}
        />
      </div>
      <div role="group" aria-label="Zoom" className="flex justify-center gap-2 pb-1">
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
      </div>
    </>
  );
}

function ViewerBar({
  canPage,
  hasPrevious,
  hasNext,
  onPrevious,
  onNext,
  downloadUrl,
}: {
  canPage: boolean;
  hasPrevious: boolean;
  hasNext: boolean;
  onPrevious: () => void;
  onNext: () => void;
  downloadUrl: string | undefined;
}) {
  return (
    <div
      role="toolbar"
      aria-label="File viewer"
      className="flex items-center justify-center gap-2 px-3 pt-2 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
    >
      {canPage ? (
        <>
          <Button
            type="button"
            variant="secondary"
            className="h-11 min-w-11"
            aria-label="Previous"
            disabled={!hasPrevious}
            onClick={onPrevious}
          >
            <ChevronLeftIcon aria-hidden="true" />
          </Button>
          <Button
            type="button"
            variant="secondary"
            className="h-11 min-w-11"
            aria-label="Next"
            disabled={!hasNext}
            onClick={onNext}
          >
            <ChevronRightIcon aria-hidden="true" />
          </Button>
        </>
      ) : null}
      <Button
        type="button"
        variant="secondary"
        className="h-11 min-w-11"
        disabled={!downloadUrl}
        onClick={() => {
          if (downloadUrl) startDownload(downloadUrl);
        }}
      >
        <DownloadIcon aria-hidden="true" />
        Download
      </Button>
      <DialogPrimitive.Close asChild>
        <Button type="button" variant="secondary" className="h-11 min-w-11">
          <XIcon aria-hidden="true" />
          Close
        </Button>
      </DialogPrimitive.Close>
    </div>
  );
}
