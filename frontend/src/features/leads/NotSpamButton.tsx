import { useState } from "react";
import { toast } from "sonner";
import { ApiError, errorDetails } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { useMarkNotSpam } from "./queries";

function notSpamError(err: unknown): string {
  if (err instanceof ApiError && err.status === 404) {
    return "This lead is no longer available. It may have been archived.";
  }
  if (err instanceof ApiError && err.status === 422) {
    const code = errorDetails(err)[0]?.code;
    if (code === "not_possible_spam") return "This lead was already moved to your pipeline.";
    if (code === "missing_email") return "This lead has no email address to make a contact from.";
    return "The email address saved with this lead isn't valid. Add the lead by hand instead.";
  }
  return "We couldn't update this lead. Please try again.";
}

/** Owner/PM: the possible-spam lead is real. It joins the pipeline as New with its contact. */
export function NotSpamButton({ leadId, title }: { leadId: string; title: string }) {
  const mark = useMarkNotSpam();
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setError(null);
    try {
      await mark.mutateAsync(leadId);
      toast.success("Moved to your pipeline as a new lead.");
    } catch (err) {
      setError(notSpamError(err));
    }
  }

  return (
    <div className="flex min-w-0 flex-col items-start gap-1">
      <Button
        type="button"
        variant="outline"
        className="h-11"
        disabled={mark.isPending}
        aria-label={`Not spam: ${title}`}
        onClick={() => {
          void confirm();
        }}
      >
        Not spam
      </Button>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
