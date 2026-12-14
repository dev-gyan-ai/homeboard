import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { api } from "@/api/client";
import { ApiError, unwrapJson } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { COST_TYPE_LABELS } from "@/features/catalog/items/costTypes";
import { orgHeaders } from "@/features/orgs/queries";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { formatMoney } from "@/lib/money";
import { catalogSourcesQuery } from "../../catalog-picker/sources";
import { sheetErrorMessage } from "../../sheet/errors";
import type { SheetLine } from "../../sheet/types";
import { useEnqueueSheetMutation } from "../../sheet/useEstimateSheetActions";

function applyErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.code === "item_archived") {
    return "That catalog item is archived, so its price can't be applied.";
  }
  if (err instanceof ApiError && err.code === "no_catalog_item") {
    return "This line isn't linked to a catalog item.";
  }
  return sheetErrorMessage(err, "We couldn't update the price. Please try again.");
}

/**
 * Where a line came from (S2-007): item name, archived note, cost type and, when the catalog
 * price moved, "Catalog price is now $X" with an explicit update button. Shown only with
 * `financials.view`; lines typed by hand show nothing. Nothing updates automatically.
 */
export function LineCatalogInfoSlot({
  estimateId,
  line,
  editable,
}: {
  estimateId: string;
  line: SheetLine;
  editable: boolean;
}): ReactNode {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const canView = usePermission(PERM.FINANCIALS_VIEW);
  const enqueue = useEnqueueSheetMutation(estimateId);
  const [saving, setSaving] = useState(false);
  const linked = line.catalog_item_id !== null;
  const sources = useQuery(catalogSourcesQuery(orgId, estimateId, linked && canView));
  if (!linked || !canView) return null;
  const source = sources.data?.find((s) => s.line_id === line.id);

  async function apply() {
    setSaving(true);
    try {
      await enqueue(async (base_version) =>
        unwrapJson(
          await api.POST("/api/v1/estimate-lines/{line_id}/apply-catalog-price", {
            params: { path: { line_id: line.id } },
            body: { base_version },
            headers: orgHeaders(orgId),
          }),
        ),
      );
    } catch (err) {
      toast.error(applyErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-1 text-xs text-muted-foreground">
      <p>
        {source ? (
          <>
            From catalog: {source.item_name}
            {source.item_archived ? " (archived)" : ""}
          </>
        ) : null}
        {line.cost_type ? (
          <>
            {source ? " · " : ""}
            <span>{COST_TYPE_LABELS[line.cost_type]}</span>
          </>
        ) : null}
      </p>
      {source?.price_differs ? (
        <div className="flex flex-wrap items-center gap-2">
          <span>Catalog price is now {formatMoney(source.catalog_unit_cost)}</span>
          {editable && !source.item_archived ? (
            <Button
              type="button"
              variant="outline"
              className="min-h-11"
              disabled={saving}
              onClick={() => void apply()}
            >
              Update to catalog price
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
