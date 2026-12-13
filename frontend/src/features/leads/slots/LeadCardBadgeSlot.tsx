import type { ReactNode } from "react";
import { OverdueBadge } from "../activity/OverdueBadge";

/**
 * Badge slot on a lead card (the S1-003 list and the S1-004 board), filled by S1-005 with the
 * "Overdue" badge. The props type is the contract S1-003 and S1-004 rely on.
 */
export const LeadCardBadgeSlot: (props: { leadId: string }) => ReactNode = ({ leadId }) => (
  <OverdueBadge leadId={leadId} />
);
