import { useState, type ReactNode } from "react";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { orgHeaders } from "@/features/orgs/queries";
import { CatalogPickerSheet, type CatalogSelection } from "../../catalog-picker/CatalogPickerSheet";
import { catalogAddErrorMessage } from "../../catalog-picker/errors";
import type { SheetGroup } from "../../sheet/types";
import { useEnqueueSheetMutation } from "../../sheet/useEstimateSheetActions";

/** "Add from catalog" in the sheet toolbar (S2-007). Only shown when the estimate is editable. */
export function CatalogPickerSlot({
  estimateId,
  groups,
  editable,
}: {
  estimateId: string;
  groups: SheetGroup[];
  editable: boolean;
}): ReactNode {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const enqueue = useEnqueueSheetMutation(estimateId);
  const [open, setOpen] = useState(false);
  if (!editable) return null;

  async function confirm(selection: CatalogSelection): Promise<void> {
    await enqueue(async (base_version) =>
      unwrapJson(
        await api.POST("/api/v1/estimates/{estimate_id}/lines/from-catalog", {
          params: { path: { estimate_id: estimateId } },
          body: {
            group_id: selection.groupId,
            new_group_name: selection.newGroupName,
            items: selection.items.map((i) => ({
              catalog_item_id: i.catalogItemId,
              quantity: i.quantity,
            })),
            base_version,
          },
          headers: orgHeaders(orgId),
        }),
      ),
    );
    toast.success(
      selection.items.length === 1
        ? "Added 1 line"
        : `Added ${String(selection.items.length)} lines`,
    );
    setOpen(false);
  }

  return (
    <>
      <Button
        type="button"
        variant="outline"
        className="min-h-11"
        onClick={() => {
          setOpen(true);
        }}
      >
        Add from catalog
      </Button>
      <CatalogPickerSheet
        open={open}
        onOpenChange={setOpen}
        groups={groups}
        onConfirm={confirm}
        errorMessage={catalogAddErrorMessage}
      />
    </>
  );
}
