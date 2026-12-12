import { TableCell, TableRow } from "@/components/ui/table";
import { FILE_DRAG_TYPE } from "./dragTypes";
import { clickedControl, fileMeta } from "./fileMeta";
import { FileRowMenu } from "./FileRowMenu";
import { useFileOpener } from "./media/fileOpener";
import { FileThumb } from "./media/FileThumb";
import { FileBadges } from "./sharing/FileBadges";
import type { FileOut } from "./types";

/** A desktop table row (AC4). Clicking the row or the name opens the file. */
export function FileRow({
  file,
  siblings,
  timeZone,
}: {
  file: FileOut;
  siblings: readonly FileOut[];
  timeZone: string | undefined;
}) {
  const opener = useFileOpener();
  const meta = fileMeta(file, timeZone);
  const open = () => {
    opener.open(file, siblings);
  };
  return (
    <TableRow
      className="cursor-pointer"
      draggable
      onDragStart={(event) => {
        event.dataTransfer.setData(FILE_DRAG_TYPE, file.id);
        event.dataTransfer.effectAllowed = "move";
      }}
      onClick={(event) => {
        if (!clickedControl(event)) open();
      }}
    >
      <TableCell className="max-w-0">
        <div className="flex min-w-0 items-center gap-3">
          <FileThumb file={file} size="row" />
          <div className="flex min-w-0 flex-col items-start gap-1">
            <button
              type="button"
              title={file.name}
              className="max-w-full truncate rounded-sm text-left font-medium hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
              onClick={open}
            >
              {file.name}
            </button>
            <FileBadges file={file} />
          </div>
        </div>
      </TableCell>
      <TableCell className="whitespace-nowrap text-muted-foreground">{meta.size}</TableCell>
      <TableCell className="truncate text-muted-foreground" title={meta.uploader}>
        {meta.uploader}
      </TableCell>
      <TableCell className="whitespace-nowrap text-muted-foreground">
        <time dateTime={file.uploaded_at}>{meta.uploaded}</time>
      </TableCell>
      <TableCell className="text-right">
        <FileRowMenu file={file} siblings={siblings} />
      </TableCell>
    </TableRow>
  );
}
