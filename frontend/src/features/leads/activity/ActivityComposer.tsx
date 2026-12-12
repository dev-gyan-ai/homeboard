import { useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useCurrentOrg } from "@/features/orgs/hooks";
import { cn } from "@/lib/utils";
import {
  ACTIVITY_BODY_MAX,
  BAD_TIME_MESSAGE,
  KIND_LABELS,
  activityErrorMessage,
  bodyProblem,
} from "./activityText";
import { KindPicker } from "./KindPicker";
import { useAddActivity, type ActivityKind } from "./queries";
import { localInputToIso } from "./time";

const PLACEHOLDERS: Record<ActivityKind, string> = {
  note: "Add a note",
  call: "What was said on the call?",
  email: "What was in the email?",
};

/**
 * Log a note, call or email on a lead (S1-005 AC1, AC11). "When" is optional (the server uses
 * now) and is read in the organization's time zone. Below `md` the composer is pinned to the
 * bottom of the screen (with safe-area padding); from `md` up it is an ordinary card.
 */
export function ActivityComposer({ leadId, className }: { leadId: string; className?: string }) {
  const id = useId();
  const timeZone = useCurrentOrg().data?.timezone;
  const add = useAddActivity(leadId);
  const [kind, setKind] = useState<ActivityKind>("note");
  const [body, setBody] = useState("");
  const [when, setWhen] = useState("");
  const [error, setError] = useState<string | null>(null);
  const count = body.trim().length;

  async function submit() {
    const problem = bodyProblem(body);
    if (problem) {
      setError(problem);
      return;
    }
    let occurredAt: string | null = null;
    if (when !== "") {
      occurredAt = localInputToIso(when, timeZone);
      if (occurredAt === null) {
        setError(BAD_TIME_MESSAGE);
        return;
      }
    }
    setError(null);
    try {
      await add.mutateAsync({ kind, body: body.trim(), occurred_at: occurredAt });
      setBody("");
      setWhen("");
      toast.success(`${KIND_LABELS[kind]} added.`);
    } catch (err) {
      setError(activityErrorMessage(err));
    }
  }

  return (
    <form
      aria-label="Add to timeline"
      data-testid="activity-composer"
      className={cn(
        "sticky bottom-0 z-10 flex min-w-0 flex-col gap-3 border-t bg-background pt-3",
        "pb-[max(0.75rem,env(safe-area-inset-bottom))]",
        "md:static md:rounded-xl md:border md:p-4",
        className,
      )}
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <KindPicker value={kind} onChange={setKind} disabled={add.isPending} />
      <div className="flex flex-col gap-1">
        <Label htmlFor={`${id}-body`} className="sr-only">
          {`${KIND_LABELS[kind]} text`}
        </Label>
        <Textarea
          id={`${id}-body`}
          rows={2}
          placeholder={PLACEHOLDERS[kind]}
          maxLength={ACTIVITY_BODY_MAX + 100}
          aria-invalid={error ? true : undefined}
          aria-describedby={`${id}-count${error ? ` ${id}-error` : ""}`}
          value={body}
          onChange={(e) => {
            setBody(e.target.value);
          }}
        />
        <p
          id={`${id}-count`}
          className={cn(
            "text-sm text-muted-foreground",
            count > ACTIVITY_BODY_MAX && "text-destructive",
          )}
        >
          {`${String(count)} / ${String(ACTIVITY_BODY_MAX)}`}
        </p>
      </div>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <div className="flex min-w-0 flex-col gap-1 sm:w-64">
          <Label htmlFor={`${id}-when`}>When (optional)</Label>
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
        <Button type="submit" className="min-h-11 sm:ml-auto" disabled={add.isPending}>
          {add.isPending ? "Saving…" : `Add ${KIND_LABELS[kind].toLowerCase()}`}
        </Button>
      </div>
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </form>
  );
}
