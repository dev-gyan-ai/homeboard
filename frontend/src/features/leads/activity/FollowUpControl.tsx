import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { BellIcon } from "lucide-react";
import { toast } from "sonner";
import { ApiError, errorDetails } from "@/api/errors";
import { Badge } from "@/components/ui/badge";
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
import { meQuery } from "@/features/auth/meQuery";
import { TeamMemberSelect } from "@/features/team/TeamMemberSelect";
import { formatCalendarDate } from "../format";
import type { Lead } from "../queries";
import { CONTROL_CHARS_MESSAGE, hasControlChars } from "../schemas";
import {
  leadFollowUpQuery,
  useClearFollowUp,
  useCompleteFollowUp,
  useSetFollowUp,
  type FollowUp,
} from "./queries";

export const FOLLOW_UP_NOTE_MAX = 200;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const CLOSED_MESSAGE = "Won and Lost leads can't get a new follow-up.";

function setErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const details = errorDetails(err);
    const codes = details.map((d) => d.code);
    if (codes.includes("due_in_past")) return "Pick today or a later date.";
    if (codes.includes("lead_closed")) return CLOSED_MESSAGE;
    if (codes.includes("invalid_assignee")) return "Choose someone from your team.";
    if (err.status === 422 && details.some((d) => d.field === "body.note")) {
      return details.some((d) => d.code === "text_invalid")
        ? CONTROL_CHARS_MESSAGE
        : `The note can be at most ${String(FOLLOW_UP_NOTE_MAX)} characters.`;
    }
    if (err.status === 422 && details.some((d) => d.field === "body.due_on")) {
      return "Pick a date.";
    }
    if (err.status === 404) return "This lead is no longer available.";
  }
  return "We couldn't save the follow-up. Please try again.";
}

function closeErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (errorDetails(err).some((d) => d.code === "follow_up_closed")) {
      return "This follow-up was already closed.";
    }
    if (err.status === 404) return "This follow-up is no longer available.";
  }
  return "We couldn't update the follow-up. Please try again.";
}

function SetFollowUpDialog({
  lead,
  current,
  orgToday,
  open,
  onOpenChange,
}: {
  lead: Lead;
  current: FollowUp | null;
  orgToday: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const id = useId();
  const me = useQuery(meQuery).data?.user.id ?? null;
  const save = useSetFollowUp(lead.id);
  const [due, setDue] = useState(current && current.due_on >= orgToday ? current.due_on : orgToday);
  const [note, setNote] = useState(current?.note ?? "");
  const [assignee, setAssignee] = useState<string | null>(
    current?.assignee.id ?? lead.salesperson?.id ?? me,
  );
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    if (!DATE_RE.test(due)) {
      setError("Pick a date.");
      return;
    }
    // Plain string comparison of ISO dates; "today" itself comes from the server.
    if (due < orgToday) {
      setError("Pick today or a later date.");
      return;
    }
    const trimmed = note.trim();
    if (trimmed.length > FOLLOW_UP_NOTE_MAX) {
      setError(`The note can be at most ${String(FOLLOW_UP_NOTE_MAX)} characters.`);
      return;
    }
    if (hasControlChars(trimmed)) {
      setError(CONTROL_CHARS_MESSAGE);
      return;
    }
    setError(null);
    try {
      await save.mutateAsync({
        due_on: due,
        note: trimmed === "" ? null : trimmed,
        assignee_user_id: assignee,
      });
      onOpenChange(false);
      toast.success(`Follow-up set for ${formatCalendarDate(due)}.`);
    } catch (err) {
      setError(setErrorMessage(err));
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!save.isPending) onOpenChange(next);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{current ? "Change follow-up" : "Set follow-up"}</DialogTitle>
          <DialogDescription>
            {current
              ? "The new date replaces the current follow-up."
              : "Pick a date to follow up on this lead."}
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <div className="flex flex-col gap-2">
            <Label htmlFor={`${id}-due`}>Follow up on</Label>
            <Input
              id={`${id}-due`}
              type="date"
              className="h-11"
              min={orgToday}
              required
              value={due}
              onChange={(e) => {
                setDue(e.target.value);
              }}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor={`${id}-note`}>Note (optional)</Label>
            <Input
              id={`${id}-note`}
              className="h-11"
              maxLength={FOLLOW_UP_NOTE_MAX + 50}
              value={note}
              onChange={(e) => {
                setNote(e.target.value);
              }}
            />
          </div>
          <TeamMemberSelect label="Assigned to" value={assignee} onChange={setAssignee} />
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
              disabled={save.isPending}
              onClick={() => {
                onOpenChange(false);
              }}
            >
              Cancel
            </Button>
            <Button type="submit" className="min-h-11" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save follow-up"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/**
 * The lead's follow-up under the detail header (S1-005 AC4, AC7): "Follow up on <date>" with
 * assignee and note, or "No follow-up"; set, change, mark done or clear. Won and Lost leads
 * can't get a new follow-up, but an existing one can still be closed.
 */
export function FollowUpControl({ lead }: { lead: Lead }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const query = useQuery(leadFollowUpQuery(orgId, lead.id));
  const complete = useCompleteFollowUp();
  const clear = useClearFollowUp();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const closed = lead.status === "won" || lead.status === "lost";
  const busy = complete.isPending || clear.isPending;

  if (query.isPending) {
    return <Skeleton aria-label="Loading follow-up" className="h-11 w-64" />;
  }
  if (query.isError) {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-destructive">We couldn&apos;t load the follow-up.</span>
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
  const { follow_up: followUp, org_today: orgToday } = query.data;

  async function close(action: "done" | "clear", id: string) {
    setError(null);
    try {
      if (action === "done") {
        await complete.mutateAsync(id);
        toast.success("Follow-up marked done.");
      } else {
        await clear.mutateAsync(id);
        toast.success("Follow-up cleared.");
      }
    } catch (err) {
      setError(closeErrorMessage(err));
    }
  }

  return (
    <section
      aria-label="Follow-up"
      className="flex min-w-0 flex-col gap-2 rounded-xl border p-3"
      data-testid="follow-up-control"
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <BellIcon aria-hidden="true" className="size-4 text-muted-foreground" />
        {followUp ? (
          <>
            <span className="font-medium">{`Follow up on ${formatCalendarDate(followUp.due_on)}`}</span>
            {followUp.bucket === "overdue" ? <Badge variant="destructive">Overdue</Badge> : null}
            {followUp.bucket === "today" ? <Badge>Today</Badge> : null}
          </>
        ) : (
          <span className="text-muted-foreground">No follow-up</span>
        )}
      </div>
      {followUp ? (
        <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
          {`Assigned to ${followUp.assignee.display_name}`}
          {followUp.note ? ` · ${followUp.note}` : ""}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          disabled={closed || busy}
          aria-describedby={closed ? `closed-${lead.id}` : undefined}
          onClick={() => {
            setError(null);
            setOpen(true);
          }}
        >
          {followUp ? "Change follow-up" : "Set follow-up"}
        </Button>
        {followUp ? (
          <>
            <Button
              type="button"
              className="min-h-11"
              disabled={busy}
              onClick={() => void close("done", followUp.id)}
            >
              Mark done
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="min-h-11"
              disabled={busy}
              onClick={() => void close("clear", followUp.id)}
            >
              Clear
            </Button>
          </>
        ) : null}
      </div>
      {closed ? (
        <p id={`closed-${lead.id}`} className="text-sm text-muted-foreground">
          {CLOSED_MESSAGE}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      {open ? (
        <SetFollowUpDialog
          lead={lead}
          current={followUp}
          orgToday={orgToday}
          open={open}
          onOpenChange={setOpen}
        />
      ) : null}
    </section>
  );
}
