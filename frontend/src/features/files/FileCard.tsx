import { fileMeta } from "./fileMeta";
import { FileRowMenu } from "./FileRowMenu";
import { useFileOpener } from "./media/fileOpener";
import { FileThumb } from "./media/FileThumb";
import { FileBadges } from "./sharing/FileBadges";
import type { FileOut } from "./types";

/** A file on a phone (AC11): the whole card opens the file; the menu sits on the right. */
export function FileCard({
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
  return (
    <li className="relative flex min-h-16 min-w-0 items-center gap-3 rounded-xl border p-3 has-[button:focus-visible]:ring-[3px] has-[button:focus-visible]:ring-ring/50">
      <FileThumb file={file} size="row" />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <button
          type="button"
          title={file.name}
          className="truncate text-left font-medium outline-none after:absolute after:inset-0 after:content-['']"
          onClick={() => {
            opener.open(file, siblings);
          }}
        >
          {file.name}
        </button>
        <p className="flex min-w-0 flex-wrap gap-x-2 text-sm text-muted-foreground">
          <span>{meta.size}</span>
          <span aria-hidden="true">·</span>
          <span className="min-w-0 truncate">{meta.uploader}</span>
          <span aria-hidden="true">·</span>
          <time dateTime={file.uploaded_at}>{meta.uploaded}</time>
        </p>
        <FileBadges file={file} />
      </div>
      <div className="relative z-10">
        <FileRowMenu file={file} siblings={siblings} />
      </div>
    </li>
  );
}
