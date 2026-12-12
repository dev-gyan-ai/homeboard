import { Link } from "@tanstack/react-router";
import { ApiError } from "@/api/errors";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";

/** A lead that couldn't be loaded: "not found" for a 404 (archived or another company's). */
export function LeadLoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const notFound = error instanceof ApiError && error.status === 404;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold">Lead</h1>
      {notFound ? (
        <EmptyState title="Lead not found">
          It may have been archived, or it belongs to another company.
        </EmptyState>
      ) : (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-destructive">We couldn&apos;t load this lead.</p>
          <Button type="button" variant="outline" onClick={onRetry}>
            Try again
          </Button>
        </div>
      )}
      <Link
        to="/leads"
        className="inline-flex min-h-11 items-center self-start text-primary underline"
      >
        Back to leads
      </Link>
    </div>
  );
}
