import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { formatMoney } from "@/lib/money";
import { formatMoneyDelta } from "@/lib/numbers";
import { EstimateStatusChip } from "../header/EstimateStatusChip";
import { useVersions } from "./queries";

function formatWhen(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
}

/**
 * Every version of the estimate as a card list (newest first): version, status, grand total,
 * the signed change from the previous version (server string), who created it and when.
 * Tapping a card opens that version, read-only when it is no longer a Draft.
 */
export function VersionHistorySheet({
  estimateId,
  currentId,
  open,
  onOpenChange,
}: {
  estimateId: string;
  currentId: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const versions = useVersions(estimateId, open);
  const rows = versions.data ? [...versions.data].reverse() : [];
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full max-w-none overflow-y-auto md:max-w-md">
        <SheetHeader>
          <SheetTitle>Version history</SheetTitle>
          <SheetDescription>Totals are exactly what each version showed.</SheetDescription>
        </SheetHeader>
        {versions.isPending ? (
          <div role="status" aria-label="Loading versions" className="flex flex-col gap-3">
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-20 w-full" />
          </div>
        ) : versions.isError ? (
          <div className="flex flex-col items-start gap-2">
            <p role="alert" className="text-sm text-destructive">
              We couldn&apos;t load the version history.
            </p>
            <Button type="button" className="min-h-11" onClick={() => void versions.refetch()}>
              Try again
            </Button>
          </div>
        ) : rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">No versions yet.</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {rows.map((v) => (
              <li key={v.id}>
                <Link
                  to="/estimates/$estimateId"
                  params={{ estimateId: v.id }}
                  onClick={() => {
                    onOpenChange(false);
                  }}
                  aria-label={`Open version ${String(v.version)}`}
                  aria-current={v.id === currentId ? "page" : undefined}
                  className="flex min-h-11 flex-col gap-1 rounded-md border p-3 hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none aria-[current=page]:border-primary"
                >
                  <span className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{`v${String(v.version)}`}</span>
                    <EstimateStatusChip status={v.status} />
                  </span>
                  <span className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-medium">{formatMoney(v.grand_total)}</span>
                    {v.delta_from_previous !== null ? (
                      <span
                        className="text-sm text-muted-foreground"
                        data-testid={`delta-${String(v.version)}`}
                      >
                        {`${formatMoneyDelta(v.delta_from_previous)} vs previous`}
                      </span>
                    ) : null}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {`${v.created_by ? `${v.created_by.display_name}, ` : ""}${formatWhen(v.created_at)}`}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </SheetContent>
    </Sheet>
  );
}
