import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import type { EstimateOwner } from "../../header/queries";
import { StartFromTemplateSheet } from "../../templates/StartFromTemplateSheet";

/** "Start from template" on the owner estimate lists (S2-010 AC3): `estimates.manage` only. */
export const StartFromTemplateSlot: (props: { owner: EstimateOwner }) => ReactNode = ({
  owner,
}) => {
  const canManage = usePermission(PERM.ESTIMATES_MANAGE);
  const [open, setOpen] = useState(false);
  if (!canManage) return null;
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
        Start from template
      </Button>
      <StartFromTemplateSheet owner={owner} open={open} onOpenChange={setOpen} />
    </>
  );
};
