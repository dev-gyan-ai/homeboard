import { CircleAlertIcon, CircleCheckIcon, XIcon } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { formatBytes } from "@/lib/format";
import { cn } from "@/lib/utils";
import { ACTIVE_STATUSES, useUploadQueue, type UploadItem } from "./uploadQueue";

function statusText(item: UploadItem): string {
  switch (item.status) {
    case "queued":
      return "Waiting…";
    case "uploading":
      return `Uploading ${String(Math.round(item.progress * 100))}%`;
    case "finishing":
      return "Finishing…";
    case "done":
      return "Uploaded";
    case "failed":
      return "Upload failed";
    case "rejected":
      return "Can't upload";
  }
}

function summary(items: readonly UploadItem[]): string {
  const active = items.filter((item) => ACTIVE_STATUSES.has(item.status)).length;
  const done = items.filter((item) => item.status === "done").length;
  const failed = items.filter((item) => item.status === "failed").length;
  const parts: string[] = [];
  if (active > 0) parts.push(`Uploading ${String(active)} ${active === 1 ? "file" : "files"}`);
  if (done > 0) parts.push(`${String(done)} uploaded`);
  if (failed > 0) parts.push(`${String(failed)} failed`);
  return parts.join(", ");
}

function UploadRow({ item }: { item: UploadItem }) {
  const queue = useUploadQueue();
  const active = ACTIVE_STATUSES.has(item.status);
  const problem = item.status === "failed" || item.status === "rejected";
  const percent = Math.round(item.progress * 100);
  return (
    <li className="flex min-w-0 flex-col gap-2 border-b py-3 last:border-b-0">
      <div className="flex min-w-0 items-center gap-3">
        {item.status === "done" ? (
          <CircleCheckIcon aria-hidden="true" className="size-5 shrink-0 text-green-700" />
        ) : problem ? (
          <CircleAlertIcon aria-hidden="true" className="size-5 shrink-0 text-destructive" />
        ) : null}
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={item.name}>
            {item.name}
          </p>
          <p className={cn("text-sm", problem ? "text-destructive" : "text-muted-foreground")}>
            {statusText(item)}
            {item.status === "done" || active ? ` · ${formatBytes(item.size)}` : null}
          </p>
        </div>
        {item.status === "failed" ? (
          <Button
            type="button"
            variant="outline"
            aria-label={`Retry ${item.name}`}
            onClick={() => {
              queue.retry(item.id);
            }}
          >
            Retry
          </Button>
        ) : null}
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={active ? `Cancel upload of ${item.name}` : `Dismiss ${item.name}`}
          onClick={() => {
            if (active) queue.cancel(item.id);
            else queue.dismiss(item.id);
          }}
        >
          <XIcon aria-hidden="true" />
        </Button>
      </div>
      {problem && item.message ? (
        <p className="text-sm break-words text-muted-foreground">{item.message}</p>
      ) : null}
      {item.status === "uploading" || item.status === "finishing" ? (
        <div
          role="progressbar"
          aria-label={`Uploading ${item.name}`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          className="h-2 w-full overflow-hidden rounded-full bg-muted"
        >
          <div
            className="h-full rounded-full bg-primary transition-[width]"
            style={{ width: `${String(percent)}%` }}
          />
        </div>
      ) : null}
    </li>
  );
}

/** Each picked file with its own progress, result and Retry (S1-011 AC1–AC3). */
export function UploadPanel() {
  const queue = useUploadQueue();
  const { items, batchError } = queue;
  if (items.length === 0 && !batchError) return null;
  const finished = items.some((item) => item.status === "done" || item.status === "rejected");
  return (
    <section aria-label="Uploads" className="flex min-w-0 flex-col gap-2 rounded-xl border p-3">
      {batchError ? (
        <Alert variant="destructive">
          <AlertDescription className="flex items-center justify-between gap-2">
            <span>{batchError}</span>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Dismiss"
              onClick={queue.dismissBatchError}
            >
              <XIcon aria-hidden="true" />
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}
      {items.length > 0 ? (
        <>
          <div className="flex min-w-0 items-center justify-between gap-2">
            <p className="text-sm font-medium" aria-live="polite">
              {summary(items) || "Uploads"}
            </p>
            {finished ? (
              <Button type="button" variant="ghost" onClick={queue.clearFinished}>
                Clear finished
              </Button>
            ) : null}
          </div>
          <ul className="min-w-0">
            {items.map((item) => (
              <UploadRow key={item.id} item={item} />
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}
