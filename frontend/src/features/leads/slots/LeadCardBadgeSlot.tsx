import type { ReactNode } from "react";

/**
 * Badge slot on a lead card (the S1-003 list and the S1-004 board). S1-003 stub (renders
 * nothing); S1-005 owns this file and fills it with the "Overdue" badge. The props type is the
 * contract S1-005 keeps.
 */
export const LeadCardBadgeSlot: (props: { leadId: string }) => ReactNode = () => null;
