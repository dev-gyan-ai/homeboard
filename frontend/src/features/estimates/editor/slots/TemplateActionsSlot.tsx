import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import type { Estimate } from "../../header/queries";
import { SaveAsTemplateDialog } from "../../templates/SaveAsTemplateDialog";

/** "Save as template" on the estimate editor (S2-010 AC1): any status, `estimates.manage` only. */
export const TemplateActionsSlot: (props: { estimate: Estimate }) => ReactNode = ({ estimate }) => {
  const canManage = usePermission(PERM.ESTIMATES_MANAGE);
  const [open, setOpen] = useState(false);
  if (!canManage) return null;
  return (
    <div>
      <Button
        type="button"
        variant="outline"
        className="min-h-11"
        onClick={() => {
          setOpen(true);
        }}
      >
        Save as template
      </Button>
      <SaveAsTemplateDialog
        estimateId={estimate.id}
        estimateName={estimate.name}
        open={open}
        onOpenChange={setOpen}
      />
    </div>
  );
};
