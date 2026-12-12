import { UploadIcon } from "lucide-react";
import { useRef, useState, type DragEvent, type ReactNode } from "react";
import { FILE_DRAG_TYPE } from "../dragTypes";

function carriesFiles(event: DragEvent): boolean {
  const types = Array.from(event.dataTransfer.types);
  // A file row dragged onto a folder (S1-012) is not an upload.
  return types.includes("Files") && !types.includes(FILE_DRAG_TYPE);
}

/** Desktop drag and drop over the Files tab (S1-011 AC1). Off when `enabled` is false. */
export function DropZone({
  enabled,
  onFiles,
  children,
}: {
  enabled: boolean;
  onFiles: (files: File[]) => void;
  children: ReactNode;
}) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);

  if (!enabled) return children;

  return (
    <div
      className="relative min-w-0"
      onDragEnter={(event) => {
        if (!carriesFiles(event)) return;
        event.preventDefault();
        depth.current += 1;
        setOver(true);
      }}
      onDragOver={(event) => {
        if (!carriesFiles(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
      }}
      onDragLeave={(event) => {
        if (!carriesFiles(event)) return;
        depth.current = Math.max(0, depth.current - 1);
        if (depth.current === 0) setOver(false);
      }}
      onDrop={(event) => {
        if (!carriesFiles(event)) return;
        event.preventDefault();
        depth.current = 0;
        setOver(false);
        const files = Array.from(event.dataTransfer.files);
        if (files.length > 0) onFiles(files);
      }}
    >
      {children}
      {over ? (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center rounded-xl border-2 border-dashed border-primary bg-background/90"
        >
          <p className="flex items-center gap-2 text-lg font-medium">
            <UploadIcon className="size-6" />
            Drop files to upload
          </p>
        </div>
      ) : null}
    </div>
  );
}
