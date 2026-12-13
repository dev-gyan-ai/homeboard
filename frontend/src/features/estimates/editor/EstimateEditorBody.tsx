import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/EmptyState";
import { ApiError } from "@/api/errors";
import { SheetEditor } from "../sheet/SheetEditor";
import { useEstimateSheet } from "../sheet/queries";
import { toSheetView } from "../sheet/types";
import { useEstimateSheetActions } from "../sheet/useEstimateSheetActions";
import type { Estimate } from "../header/queries";
import { readOnlyBanner } from "./readOnlyBanner";
import { CatalogPickerSlot } from "./slots/CatalogPickerSlot";
import { LineCatalogInfoSlot } from "./slots/LineCatalogInfoSlot";

/** Groups, lines and totals of an estimate (S2-006): loading, error and read-only states. */
export function EstimateEditorBody({ estimate }: { estimate: Estimate }) {
  const sheet = useEstimateSheet(estimate.id);
  const actions = useEstimateSheetActions(estimate.id);
  const banner = readOnlyBanner(estimate);

  if (sheet.isPending) {
    return (
      <div role="status" aria-label="Loading lines" className="flex flex-col gap-3">
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (!sheet.data) {
    const forbidden = sheet.error instanceof ApiError && sheet.error.status === 403;
    return (
      <EmptyState
        title={forbidden ? "You can't view the lines" : "We couldn't load the lines"}
        action={
          forbidden ? null : (
            <Button type="button" className="min-h-11" onClick={() => void sheet.refetch()}>
              Try again
            </Button>
          )
        }
      />
    );
  }
  const data = sheet.data;
  const editable = estimate.editable && data.estimate.editable;
  const view = toSheetView(data);
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="estimate-body">
      {banner ? (
        <Alert>
          <AlertDescription>{banner}</AlertDescription>
        </Alert>
      ) : null}
      <SheetEditor
        view={view}
        editable={editable}
        actions={actions}
        toolbar={
          <CatalogPickerSlot estimateId={estimate.id} groups={view.groups} editable={editable} />
        }
        renderLineExtra={(line) => (
          <LineCatalogInfoSlot estimateId={estimate.id} line={line} editable={editable} />
        )}
      />
    </div>
  );
}
