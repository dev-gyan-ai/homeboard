import type { ReactNode } from "react";
import { useAnyPermission } from "@/features/orgs/hooks";
import { ESTIMATES_AREA } from "../perms";
import { OwnerEstimatesList } from "./OwnerEstimatesList";

/**
 * The "Estimates" section of the lead detail page (S2-001 AC4, S2-005 AC1). Hidden for roles
 * without `estimates.manage` or `financials.view`.
 */
export const LeadEstimatesSlot: (props: { leadId: string }) => ReactNode = ({ leadId }) => {
  const allowed = useAnyPermission(...ESTIMATES_AREA);
  if (!allowed) return null;
  return (
    <section aria-labelledby={`estimates-${leadId}`} className="flex min-w-0 flex-col gap-2">
      <h2 id={`estimates-${leadId}`} className="text-lg font-semibold">
        Estimates
      </h2>
      <OwnerEstimatesList owner={{ type: "lead", id: leadId }} />
    </section>
  );
};
