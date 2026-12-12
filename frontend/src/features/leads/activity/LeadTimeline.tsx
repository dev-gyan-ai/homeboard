import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import {
  ArrowRightLeftIcon,
  CheckCircle2Icon,
  MailIcon,
  PhoneIcon,
  PlusCircleIcon,
  StickyNoteIcon,
  Trash2Icon,
  type LucideIcon,
} from "lucide-react";
import { toast } from "sonner";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useCurrentOrg } from "@/features/orgs/hooks";
import { formatTimestamp } from "../format";
import { LEAD_STATUS_LABELS } from "../options";
import {
  ACTIVITY_BODY_MAX,
  BAD_TIME_MESSAGE,
  KIND_LABELS,
  activityErrorMessage,
  bodyProblem,
} from "./activityText";
import { KindPicker } from "./KindPicker";
import {
  timelineQuery,
  useRemoveActivity,
  useUpdateActivity,
  type ActivityKind,
  type TimelineEntry,
} from "./queries";
import { isoToLocalInput, localInputToIso } from "./time";

const ICONS: Record<TimelineEntry["type"], LucideIcon> = {
  note: StickyNoteIcon,
  call: PhoneIcon,
  email: MailIcon,
  follow_up_completed: CheckCircle2Icon,
  status_change: ArrowRightLeftIcon,
  created: PlusCircleIcon,
  removed: Trash2Icon,
};

function isManual(type: TimelineEntry["type"]): type is ActivityKind {
  return type === "note" || type === "call" || type === "email";
}

function who(entry: TimelineEntry): string {
  if (entry.author) return entry.author.display_name;
  return entry.origin === "public_form" ? "Website form" : "A former teammate";
}

/** The headline of an entry: "Call", "Lead created", "Moved to Won", "Note removed". */
function headline(entry: TimelineEntry): string {
  switch (entry.type) {
    case "note":
    case "call":
    case "email":
      return KIND_LABELS[entry.type];
    case "follow_up_completed":
      return "Follow-up done";
    case "created":
      return "Lead created";
    case "status_change":
      return entry.to_status ? `Moved to ${LEAD_STATUS_LABELS[entry.to_status]}` : "Status changed";
    case "removed":
      return `${entry.removed_kind ? KIND_LABELS[entry.removed_kind] : "Entry"} removed`;
  }
}

function EditActivityDialog({
  entry,
  open,
  onOpenChange,
}: {
  entry: TimelineEntry;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const id = useId();
  const timeZone = useCurrentOrg().data?.timezone;
  const update = useUpdateActivity();
  const [kind, setKind] = useState<ActivityKind>(isManual(entry.type) ? entry.type : "note");
  const [body, setBody] = useState(entry.body ?? "");
  const [when, setWhen] = useState(isoToLocalInput(entry.occurred_at, timeZone));
  const [error, setError] = useState<string | null>(null);

  async function save() {
    const problem = bodyProblem(body);
    if (problem) {
      setError(problem);
      return;
    }
    const occurredAt = localInputToIso(when, timeZone);
    if (occurredAt === null) {
      setError(BAD_TIME_MESSAGE);
      return;
    }
    setError(null);
    try {
      await update.mutateAsync({
        id: entry.id,
        body: { kind, body: body.trim(), occurred_at: occurredAt },
      });
      onOpenChange(false);
      toast.success("Saved.");
    } catch (err) {
      setError(activityErrorMessage(err));
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!update.isPending) onOpenChange(next);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Edit entry</DialogTitle>
          <DialogDescription>Change the type, text or time.</DialogDescription>
        </DialogHeader>
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <KindPicker value={kind} onChange={setKind} disabled={update.isPending} />
          <div className="flex flex-col gap-1">
            <Label htmlFor={`${id}-body`}>Text</Label>
            <Textarea
              id={`${id}-body`}
              rows={4}
              maxLength={ACTIVITY_BODY_MAX + 100}
              aria-invalid={error ? true : undefined}
              value={body}
              onChange={(e) => {
                setBody(e.target.value);
              }}
            />
            <p className="text-sm text-muted-foreground">
              {`${String(body.trim().length)} / ${String(ACTIVITY_BODY_MAX)}`}
            </p>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor={`${id}-when`}>When</Label>
            <Input
              id={`${id}-when`}
              type="datetime-local"
              className="h-11"
              value={when}
              onChange={(e) => {
                setWhen(e.target.value);
              }}
            />
          </div>
          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              className="min-h-11"
              disabled={update.isPending}
              onClick={() => {
                onOpenChange(false);
              }}
            >
              Cancel
            </Button>
            <Button type="submit" className="min-h-11" disabled={update.isPending}>
              {update.isPending ? "Saving…" : "Save"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RemoveActivityButton({ entry }: { entry: TimelineEntry }) {
  const remove = useRemoveActivity();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const label = isManual(entry.type) ? KIND_LABELS[entry.type].toLowerCase() : "entry";

  async function confirm() {
    setError(null);
    try {
      await remove.mutateAsync(entry.id);
      setOpen(false);
      toast.success("Removed.");
    } catch (err) {
      setError(activityErrorMessage(err));
    }
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) setError(null);
      }}
    >
      <AlertDialogTrigger asChild>
        <Button type="button" variant="ghost" className="min-h-11">
          Remove
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{`Remove this ${label}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            The timeline will show that it was removed, and by whom.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={remove.isPending}>Cancel</AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            disabled={remove.isPending}
            onClick={() => void confirm()}
          >
            {remove.isPending ? "Removing…" : "Remove"}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function EntryItem({ entry, timeZone }: { entry: TimelineEntry; timeZone: string | undefined }) {
  const [editing, setEditing] = useState(false);
  const Icon = ICONS[entry.type];
  const removed = entry.type === "removed";
  const byline =
    isManual(entry.type) || entry.type === "follow_up_completed" ? who(entry) : `by ${who(entry)}`;

  return (
    <li className="flex min-w-0 gap-3" data-testid="timeline-entry" data-type={entry.type}>
      <Icon aria-hidden="true" className="mt-1 size-5 shrink-0 text-muted-foreground" />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-sm">
          <span className={removed ? "font-medium text-muted-foreground" : "font-medium"}>
            {headline(entry)}
          </span>
          <span className="[overflow-wrap:anywhere] text-muted-foreground">{byline}</span>
          <time dateTime={entry.occurred_at} className="text-muted-foreground">
            {formatTimestamp(entry.occurred_at, timeZone)}
          </time>
          {entry.edited_at ? <span className="text-muted-foreground">(edited)</span> : null}
        </div>
        {entry.body ? (
          <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{entry.body}</p>
        ) : null}
        {entry.can_edit ? (
          <div className="flex gap-1">
            <Button
              type="button"
              variant="ghost"
              className="min-h-11"
              onClick={() => {
                setEditing(true);
              }}
            >
              Edit
            </Button>
            <RemoveActivityButton entry={entry} />
            {editing ? (
              <EditActivityDialog entry={entry} open={editing} onOpenChange={setEditing} />
            ) : null}
          </div>
        ) : null}
      </div>
    </li>
  );
}

/**
 * The lead's timeline (S1-005 AC1, AC2, AC12): newest first; manual entries can be edited or
 * removed only when the server says so (`can_edit`); system entries never.
 */
export function LeadTimeline({ leadId }: { leadId: string }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const timeZone = useCurrentOrg().data?.timezone;
  const query = useQuery(timelineQuery(orgId, leadId));

  if (query.isPending) {
    return (
      <div aria-busy="true" aria-label="Loading timeline" className="flex flex-col gap-2">
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-12 w-full" />
      </div>
    );
  }
  if (query.isError) {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-destructive">We couldn&apos;t load the timeline.</span>
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          onClick={() => {
            void query.refetch();
          }}
        >
          Try again
        </Button>
      </div>
    );
  }
  const entries = query.data;
  const hasManual = entries.some((e) => isManual(e.type) || e.type === "removed");
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {hasManual ? null : <p className="text-sm text-muted-foreground">No notes yet</p>}
      <ol aria-label="Timeline" className="flex min-w-0 flex-col gap-4">
        {entries.map((entry) => (
          <EntryItem key={`${entry.type}-${entry.id}`} entry={entry} timeZone={timeZone} />
        ))}
      </ol>
    </div>
  );
}
